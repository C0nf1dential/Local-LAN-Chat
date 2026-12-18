import base64
import hashlib
import time

import state
import utilities


def handle_register(client, message):
    user_id = message.get("user_id")
    public_key_text = message.get("identity_pub")
    display_name = message.get("display_name")
    if not user_id or not public_key_text or not display_name:
        utilities.send_error(client, "invalid_request", "missing registration information")
        return
    try:
        public_key = base64.b64decode(public_key_text.encode("ascii"))
    except Exception:
        utilities.send_error(client, "invalid_request", "invalid public key")
        return
    calculated_id = hashlib.sha256(public_key).hexdigest()
    # do not trust a client supplied fingerprint without checking it
    if len(public_key) != 32 or calculated_id != user_id:
        utilities.send_error(client, "invalid_identity", "fingerprint does not match public key")
        return

    state.users_lock.acquire()
    try:
        existing = state.users.get(user_id)
        if existing and existing.get("socket") != client:
            username_taken = True
        else:
            username_taken = False
            state.users[user_id] = {
                "socket": client,
                "state": "IDLE",
                "chat_with": None,
                "identity_pub": public_key_text,
                "display_name": display_name
            }
    finally:
        state.users_lock.release()
    if username_taken:
        utilities.send_error(client, "identity_in_use")
        return
    sent = utilities.send(client, "register_result", {"message": "ok", "user_id": user_id})
    if sent:
        broadcast_user_list()


def handle_chat(from_user, to_user, payload):
    state.users_lock.acquire()
    try:
        from_info = state.users.get(from_user)
        to_info = state.users.get(to_user)
        if not from_info or not to_info or from_info["state"] != "CHATTING" or from_info["chat_with"] != to_user:
            target_socket = None
        else:
            target_socket = to_info["socket"]
    finally:
        state.users_lock.release()
    if target_socket:
        msg_type = "chat"
        msg_payload = payload
        if "type" in payload and "payload" in payload:
            msg_type = payload["type"]
            msg_payload = payload["payload"]
        utilities.send(target_socket, msg_type, msg_payload)


def handle_chat_end(from_user):
    state.users_lock.acquire()
    try:
        from_info = state.users.get(from_user)
        if not from_info:
            return
        partner = from_info.get("chat_with")
        partner_info = state.users.get(partner)
        if not partner_info:
            return
        from_socket = from_info["socket"]
        partner_socket = partner_info["socket"]
        from_info["state"] = "IDLE"
        from_info["chat_with"] = None
        partner_info["state"] = "IDLE"
        partner_info["chat_with"] = None
    finally:
        state.users_lock.release()
    utilities.send(from_socket, "chat_ended", {"message": "Chat ended"})
    utilities.send(partner_socket, "chat_ended", {"message": "Chat ended"})
    broadcast_user_list()


def broadcast_user_list():
    time.sleep(0.05)
    user_list = []
    target_sockets = []
    state.users_lock.acquire()
    try:
        # copy the visible users before releasing the shared state lock
        for user_id, info in state.users.items():
            if info["state"] == "IDLE":
                user_data = {
                    "user_id": user_id,
                    "identity_pub": info["identity_pub"],
                    "display_name": info["display_name"]
                }
                user_list.append(user_data)
                target_sockets.append(info["socket"])
    finally:
        state.users_lock.release()
    payload = {"users": user_list}
    for sock in target_sockets:
        utilities.send(sock, "user_list", payload)


def handle_chatrequest(from_user, payload):
    to_user = payload.get("target")
    if from_user == to_user:
        utilities.send(from_user, "chatrequest_result", {"message": "declined", "reason": "Cannot chat with yourself"})
        return
    state.users_lock.acquire()
    try:
        from_info = state.users.get(from_user)
        to_info = state.users.get(to_user)
        if not to_info:
            reason = "User not found"
            target_socket = None
        elif to_info["state"] != "IDLE" or to_user in state.pending_requests:
            reason = "User is busy"
            target_socket = None
        elif not from_info or from_info["state"] != "IDLE":
            reason = "You are busy"
            target_socket = None
        else:
            reason = None
            target_socket = to_info["socket"]
            state.pending_requests[to_user] = from_user
    finally:
        state.users_lock.release()
    if reason:
        utilities.send(from_user, "chatrequest_result", {"message": "declined", "from": to_user, "reason": reason})
    else:
        sent = utilities.send(target_socket, "chatrequest", {"from": from_user})
        if not sent:
            state.users_lock.acquire()
            try:
                if state.pending_requests.get(to_user) == from_user:
                    del state.pending_requests[to_user]
            finally:
                state.users_lock.release()
            utilities.send(from_user, "chatrequest_result", {
                "message": "declined", "from": to_user, "reason": "User is offline"
            })


def handle_chatrequest_result(responder, payload):
    message = payload.get("message")
    initiator = payload.get("to")
    state.users_lock.acquire()
    try:
        pending = state.pending_requests.get(responder)
        initiator_info = state.users.get(initiator)
        responder_info = state.users.get(responder)
        if pending != initiator or not initiator_info or not responder_info:
            return
        if message == "accepted":
            del state.pending_requests[responder]
            initiator_info["state"] = "CHATTING"
            initiator_info["chat_with"] = responder
            responder_info["state"] = "CHATTING"
            responder_info["chat_with"] = initiator
            initiator_socket = initiator_info["socket"]
            responder_socket = responder_info["socket"]
        elif message == "declined":
            del state.pending_requests[responder]
            initiator_socket = initiator_info["socket"]
            responder_socket = None
        else:
            return
    finally:
        state.users_lock.release()
    if message == "declined":
        utilities.send(initiator_socket, "chatrequest_result", {"message": "declined", "from": responder})
        broadcast_user_list()
        return
    first = utilities.send(responder_socket, "chat_started", {"with": initiator})
    second = utilities.send(initiator_socket, "chat_started", {"with": responder})
    if not first or not second:
        state.users_lock.acquire()
        try:
            if initiator in state.users and state.users[initiator]["chat_with"] == responder:
                state.users[initiator]["state"] = "IDLE"
                state.users[initiator]["chat_with"] = None
            if responder in state.users and state.users[responder]["chat_with"] == initiator:
                state.users[responder]["state"] = "IDLE"
                state.users[responder]["chat_with"] = None
        finally:
            state.users_lock.release()
        utilities.send(initiator_socket, "chat_ended", {"message": "Chat setup failed"})
        utilities.send(responder_socket, "chat_ended", {"message": "Chat setup failed"})
        broadcast_user_list()
