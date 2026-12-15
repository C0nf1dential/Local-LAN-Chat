import base64

import crypto_store
import handlers
import history_db
import state


def route(msg_type, payload):
    if msg_type == "register_result":
        if payload.get("message") == "ok":
            state.current_user = payload.get("user_id")
            state.current_state = state.ClientState.IDLE
            state.ui_events.put({"type": "registration_result", "payload": {"message": "ok", "user_id": state.current_user}})
        else:
            handlers.show_error("Registration failed: " + str(payload.get("error", payload.get("message", "unknown error"))))
    elif msg_type == "error":
        handlers.show_error(str(payload.get("error", "server error")) + ": " + str(payload.get("details", "")))
    elif msg_type == "user_list":
        if state.current_state == state.ClientState.IDLE:
            visible_users = []
            for user in payload.get("users", []):
                peer_id = user.get("user_id")
                identity_pub = crypto_store.decode_bytes(user.get("identity_pub", ""))
                calculated_id = crypto_store.fingerprint_from_public_bytes(identity_pub)
                if calculated_id != peer_id or peer_id == state.user_id:
                    continue
                pinned, label = history_db.pin_contact(state.database, peer_id, identity_pub, user.get("display_name", ""))
                if not pinned:
                    continue
                contact = {"identity_pub": identity_pub, "label": label, "display_name": user.get("display_name", "")}
                state.contacts[peer_id] = contact
                visible_users.append({"user_id": peer_id, "display_name": label})
            state.ui_events.put({"type": "user_list", "payload": {"users": visible_users}})
    elif msg_type == "chatrequest":
        if state.current_state == state.ClientState.IDLE:
            handlers.handle_chat_request(payload)
    elif msg_type == "chatrequest_result":
        if state.current_state == state.ClientState.IDLE:
            handlers.handle_chat_request_result(payload)
    elif msg_type == "chat_started":
        state.current_state = state.ClientState.CHATTING
        state.chat_partner = payload.get("with")
        handlers.begin_handshake(state.chat_partner, state.chat_role)
    elif msg_type == "key_exchange":
        handlers.handle_key_exchange(payload)
    elif msg_type == "chat":
        if state.current_state == state.ClientState.CHATTING:
            handlers.receive_chat_message(payload)
    elif msg_type == "chat_ended":
        partner = state.chat_partner
        state.current_state = state.ClientState.IDLE
        state.chat_partner = None
        state.chat_session = None
        state.pending_handshake = None
        state.chat_role = None
        state.ui_events.put({"type": "chat_ended", "payload": {"partner": partner, "message": payload.get("message", "")}})
