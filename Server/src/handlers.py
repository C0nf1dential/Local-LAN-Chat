import state
import utilities
import time


def handle_register(client, message):
    u = message.get('username')
    if not u:
        utilities.send_error(client, 'invalid_request', 'missing username')
        return

    with state.users_lock:
        if u in state.users:
            username_taken = True
        else:
            username_taken = False
            state.users[u] = {"socket": client, "state": "IDLE", "chat_with": None}
    if username_taken:
        utilities.send(client, 'register_result', {"message": "Username_Taken"})
        return
    # send register result then broadcast to all idle users
    if not utilities.send(client, 'register_result', {"message": "ok"}):
        with state.users_lock:
            if u in state.users and state.users[u]['socket'] == client:
                del state.users[u]
        return
    broadcast_user_list()

def handle_chat(from_username, to, payload):
    with state.users_lock:
        from_info = state.users.get(from_username)
        to_info = state.users.get(to)
        if not from_info or not to_info or from_info['state'] != 'CHATTING' or from_info['chat_with'] != to:
            return
        target_socket = to_info['socket']
    utilities.send(target_socket, 'chat', payload)

# handles chat end from one user, notifies both and returns to idle
def handle_chat_end(client, from_username):
    with state.users_lock:
        from_info = state.users.get(from_username)
        if not from_info:
            return
        partner = from_info.get('chat_with')
        if not partner or partner not in state.users:
            return
        partner_info = state.users[partner]
        from_info['state'] = 'IDLE'
        from_info['chat_with'] = None
        partner_info['state'] = 'IDLE'
        partner_info['chat_with'] = None
    
    # notify both and broadcast
    utilities.send(from_username, 'chat_ended', {"message": "Chat ended"})
    utilities.send(partner, 'chat_ended', {"message": "Chat ended"})
    broadcast_user_list()

def broadcast_user_list():
    time.sleep(0.05) # slight delay to ensure state is updated before broadcasting
    # only send idle users to idle users
    idle_users = []
    target_sockets = []

    with state.users_lock:
        for username, info in state.users.items():
            if info['state'] == "IDLE":
                idle_users.append(username)
                sock = info.get('socket')
                if sock:
                    target_sockets.append(sock)

    payload = {'users': idle_users}
    for sock in target_sockets:
        utilities.send(sock, 'user_list', payload)


def handle_chatrequest(client, from_username, payload):
    target_user = payload.get("target")
    
    # reject self-requests
    if from_username == target_user:
        utilities.send(client, 'chatrequest_result', {"message": "declined", "from": target_user, "reason": "Cannot chat with yourself"})
        return
    
    # check and reserve the target while holding the state lock
    with state.users_lock:
        target_info = state.users.get(target_user)
        from_info = state.users.get(from_username)
        target_available = target_info is not None and target_info['state'] == "IDLE"
        if target_available and target_user not in state.pending_requests and from_info and from_info['state'] == 'IDLE':
            state.pending_requests[target_user] = from_username
        else:
            target_available = False
    if target_info is None:
        utilities.send(client, 'chatrequest_result', {"message": "declined", "from": target_user, "reason": "User not found"})
        return
    if not target_available:
        utilities.send(client, 'chatrequest_result', {"message": "declined", "from": target_user, "reason": "User is busy"})
        return
    
    # forward request to target
    utilities.send(target_user, 'chatrequest', {"from": from_username})


def handle_chatrequest_result(client, from_username, payload):
    message = payload.get("message")
    to_user = payload.get("to")
    # check if to_user is still connected
    if message == "accepted":
        with state.users_lock:
            if from_username not in state.users or to_user not in state.users:
                return
            if state.pending_requests.get(from_username) != to_user:
                return
            if state.users[from_username]['state'] != "IDLE" or state.users[to_user]['state'] != "IDLE":
                return
            del state.pending_requests[from_username]
            state.users[from_username]['state'] = "CHATTING"
            state.users[from_username]['chat_with'] = to_user
            state.users[to_user]['state'] = "CHATTING"
            state.users[to_user]['chat_with'] = from_username
        
        # notify both that chat has started
        sent_result = utilities.send(to_user, 'chatrequest_result', {"message": "accepted", "from": from_username})
        sent_target = utilities.send(to_user, 'chat_started', {"with": from_username})
        sent_requester = utilities.send(from_username, 'chat_started', {"with": to_user})
        if not sent_result or not sent_target or not sent_requester:
            with state.users_lock:
                if from_username in state.users and state.users[from_username]['chat_with'] == to_user:
                    state.users[from_username]['state'] = 'IDLE'
                    state.users[from_username]['chat_with'] = None
                if to_user in state.users and state.users[to_user]['chat_with'] == from_username:
                    state.users[to_user]['state'] = 'IDLE'
                    state.users[to_user]['chat_with'] = None
            utilities.send(from_username, 'chat_ended', {"message": "Chat setup failed"})
            utilities.send(to_user, 'chat_ended', {"message": "Chat setup failed"})
            broadcast_user_list()
        
    elif message == "declined":
        with state.users_lock:
            if to_user not in state.users or state.pending_requests.get(from_username) != to_user:
                return
            del state.pending_requests[from_username]
        # forward decline to initiator
        utilities.send(to_user, 'chatrequest_result',
                      {"message": "declined", "from": from_username})
        broadcast_user_list()
