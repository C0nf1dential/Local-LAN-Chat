import os

import crypto_store
import history_db
import state
import utilities

connection_callback = None


def set_connection_callback(callback):
    global connection_callback
    connection_callback = callback


def prompt_for_server_info():
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter server IP address: ", "action": "server_ip"}})


def handle_server_ip(ip_address):
    state.server_ip = ip_address
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter server port: ", "action": "server_port"}})


def handle_server_port(port_str):
    try:
        port = int(port_str)
        if connection_callback:
            connection_callback(state.server_ip, port)
    except ValueError:
        show_error("Port must be a valid number")
        handle_server_ip(state.server_ip)


def connection_succeeded():
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter key-file PIN: ", "action": "pin"}})


def load_or_create_keys(pin):
    try:
        # load the saved identity or create it on the first run
        if crypto_store.keys_exist():
            state.identity_private_key, state.storage_key = crypto_store.load_keys(pin)
        else:
            state.identity_private_key, state.storage_key = crypto_store.create_keys(pin)
        state.identity_public_bytes = crypto_store.public_key_bytes(state.identity_private_key)
        state.user_id = crypto_store.fingerprint_from_public_bytes(state.identity_public_bytes)
        state.database = history_db.open_database()
        history_db.initialize_tables(state.database)
        state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter public display name: ", "action": "display_name"}})
    except Exception as error:
        show_error("Could not unlock or create local keys/database: " + str(error))
        connection_succeeded()


def register_display_name(display_name):
    if not display_name or not display_name.strip():
        show_error("Display name cannot be empty")
        state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter public display name: ", "action": "display_name"}})
        return
    state.display_name = display_name.strip()
    payload = {
        "user_id": state.user_id,
        "identity_pub": crypto_store.encode_bytes(state.identity_public_bytes),
        "display_name": state.display_name
    }
    # only the public key and display label go to the server
    utilities.send("register", payload)


def initiate_chat(target_user):
    state.chat_role = "initiator"
    state.chat_partner = target_user
    utilities.send("chatrequest", {"target": target_user})


def send_chat_message(message):
    if not state.chat_session:
        return
    session = state.chat_session
    if session["role"] == "initiator":
        key = session["initiator_to_responder"]
    else:
        key = session["responder_to_initiator"]
    nonce, ciphertext = crypto_store.encrypt_message(
        key, message, state.user_id, session["peer_id"], session["session_id"]
    )
    payload = {
        "sender_id": state.user_id,
        "recipient_id": session["peer_id"],
        "session_id": session["session_id"],
        "nonce": crypto_store.encode_bytes(nonce),
        "ciphertext": crypto_store.encode_bytes(ciphertext)
    }
    utilities.send("chat", payload)
    history_db.save_message(state.database, state.storage_key, session["peer_id"], state.user_id, session["peer_id"], message)
    state.ui_events.put({"type": "chat_message_local", "payload": {"message": "You: " + message}})


def end_chat():
    if state.current_state != state.ClientState.CHATTING:
        return
    utilities.send("chat_end", {"message": "ended"})


def handle_chat_request(payload):
    from_user = payload.get("from")
    contact = state.contacts.get(from_user, {})
    display = contact.get("label", from_user)
    prompt = "User '" + str(display) + "' wants to chat. Accept? (yes/no): "
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": prompt, "action": "chat_response", "username": from_user}})


def respond_to_chat_request(from_user, response):
    if response.lower().strip() == "yes":
        state.chat_role = "responder"
        state.chat_partner = from_user
        utilities.send("chatrequest_result", {"message": "accepted", "to": from_user})
    else:
        utilities.send("chatrequest_result", {"message": "declined", "to": from_user})
        state.ui_events.put({"type": "user_list_refresh", "payload": {}})


def handle_chat_request_result(payload):
    message = payload.get("message")
    if message == "accepted":
        state.ui_events.put({"type": "chat_message_local", "payload": {"message": "Chat request accepted."}})
    elif message == "declined":
        state.ui_events.put({"type": "chat_message_local", "payload": {"message": "Chat request declined."}})
        state.ui_events.put({"type": "user_list_refresh", "payload": {}})


def begin_handshake(peer_id, role):
    peer = state.contacts.get(peer_id)
    if not peer:
        show_error("Peer identity is not pinned")
        return
    ephemeral_private, ephemeral_public = crypto_store.create_ephemeral_key()
    if role == "initiator":
        # the initiator chooses the nonce for this fresh session
        session_nonce = os.urandom(16)
        state.pending_handshake = {
            "role": role, "peer_id": peer_id, "ephemeral_private": ephemeral_private,
            "ephemeral_public": ephemeral_public, "session_nonce": session_nonce
        }
        utilities.send("key_exchange", {"step": "offer", "sender_id": state.user_id, "ephemeral": crypto_store.encode_bytes(ephemeral_public), "session_nonce": crypto_store.encode_bytes(session_nonce)})
    else:
        state.pending_handshake = {
            "role": role, "peer_id": peer_id, "ephemeral_private": ephemeral_private,
            "ephemeral_public": ephemeral_public
        }


def handle_key_exchange(payload):
    step = payload.get("step")
    if step == "offer":
        # the responder signs the same initiator-first transcript
        peer_id = payload.get("sender_id")
        if peer_id != state.chat_partner or state.chat_role != "responder":
            return
        peer = state.contacts.get(peer_id)
        if not peer:
            show_error("Unknown peer identity in handshake")
            return
        begin_handshake(peer_id, "responder")
        session_nonce = crypto_store.decode_bytes(payload["session_nonce"])
        initiator_ephemeral = crypto_store.decode_bytes(payload["ephemeral"])
        pending = state.pending_handshake
        transcript = crypto_store.create_transcript(peer_id, state.user_id, initiator_ephemeral, pending["ephemeral_public"], session_nonce)
        signature = crypto_store.sign_transcript(state.identity_private_key, transcript)
        state.pending_handshake["session_nonce"] = session_nonce
        state.pending_handshake["initiator_ephemeral"] = initiator_ephemeral
        state.pending_handshake["transcript"] = transcript
        utilities.send("key_exchange", {"step": "response", "sender_id": state.user_id, "ephemeral": crypto_store.encode_bytes(pending["ephemeral_public"]), "signature": crypto_store.encode_bytes(signature)})
    elif step == "response":
        pending = state.pending_handshake
        if not pending:
            return
        peer_id = pending["peer_id"]
        if payload.get("sender_id") != peer_id:
            return
        responder_ephemeral = crypto_store.decode_bytes(payload["ephemeral"])
        transcript = crypto_store.create_transcript(state.user_id, peer_id, pending["ephemeral_public"], responder_ephemeral, pending["session_nonce"])
        signature = crypto_store.decode_bytes(payload["signature"])
        try:
            crypto_store.verify_transcript(state.contacts[peer_id]["identity_pub"], transcript, signature)
        except Exception:
            show_error("Chat handshake signature did not verify")
            return
        own_signature = crypto_store.sign_transcript(state.identity_private_key, transcript)
        # verify the pinned identity before deriving the chat keys
        keys = crypto_store.derive_directional_keys(pending["ephemeral_private"], responder_ephemeral, pending["session_nonce"], transcript)
        state.chat_session = {"role": "initiator", "peer_id": peer_id, "session_id": crypto_store.encode_bytes(pending["session_nonce"]), "initiator_to_responder": keys[0], "responder_to_initiator": keys[1]}
        utilities.send("key_exchange", {"step": "finish", "sender_id": state.user_id, "signature": crypto_store.encode_bytes(own_signature)})
        state.pending_handshake = None
        show_chat_history(peer_id)
    elif step == "finish":
        pending = state.pending_handshake
        if not pending or pending["role"] != "responder":
            return
        peer_id = pending["peer_id"]
        transcript = pending["transcript"]
        signature = crypto_store.decode_bytes(payload["signature"])
        try:
            crypto_store.verify_transcript(state.contacts[peer_id]["identity_pub"], transcript, signature)
        except Exception:
            show_error("Chat handshake signature did not verify")
            return
        keys = crypto_store.derive_directional_keys(pending["ephemeral_private"], pending["initiator_ephemeral"], pending["session_nonce"], transcript)
        state.chat_session = {"role": "responder", "peer_id": peer_id, "session_id": crypto_store.encode_bytes(pending["session_nonce"]), "initiator_to_responder": keys[0], "responder_to_initiator": keys[1]}
        state.pending_handshake = None
        show_chat_history(peer_id)


def show_chat_history(peer_id):
    rows = history_db.load_messages(state.database, state.storage_key, peer_id)
    state.ui_events.put({"type": "history_loaded", "payload": {"peer_id": peer_id, "messages": rows}})
    contact = state.contacts.get(peer_id, {})
    state.ui_events.put({"type": "chat_started", "payload": {"with": contact.get("label", peer_id)}})


def set_peer_nickname(peer_id, nickname):
    history_db.set_nickname(state.database, peer_id, nickname)
    contact = state.contacts.get(peer_id)
    if contact:
        if nickname:
            contact["label"] = nickname
        else:
            contact["label"] = contact["display_name"]


def load_peer_history(peer_id):
    show_chat_history(peer_id)


def receive_chat_message(payload):
    session = state.chat_session
    if not session or payload.get("session_id") != session["session_id"]:
        return
    if payload.get("sender_id") != session["peer_id"] or payload.get("recipient_id") != state.user_id:
        return
    if session["role"] == "initiator":
        key = session["responder_to_initiator"]
    else:
        key = session["initiator_to_responder"]
    message = crypto_store.decrypt_message(
        key, crypto_store.decode_bytes(payload["nonce"]), crypto_store.decode_bytes(payload["ciphertext"]),
        payload["sender_id"], payload["recipient_id"], payload["session_id"]
    )
    history_db.save_message(state.database, state.storage_key, session["peer_id"], payload["sender_id"], payload["recipient_id"], message)
    state.ui_events.put({"type": "chat_message", "payload": {"message": message}})


def show_error(message):
    state.ui_events.put({"type": "error", "payload": {"message": message}})


def connection_failed(error_message):
    show_error("Failed to connect to server: " + error_message)
    prompt_for_server_info()
