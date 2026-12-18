import utilities
import state
import json
import router
from json import JSONDecoder


def _cleanup_client(client):
    import handlers
    partner_socket = None
    requester_socket = None
    username = None
    state.users_lock.acquire()
    try:
        username = None
        info = None
        for current_name, current_info in state.users.items():
            if current_info.get('socket') == client:
                username = current_name
                info = current_info
                break
        if username and info:
            chat_with = info.get('chat_with')
            if chat_with in state.users:
                partner_info = state.users[chat_with]
                partner_info['state'] = 'IDLE'
                partner_info['chat_with'] = None
                partner_socket = partner_info.get('socket')
            if username in state.pending_requests:
                requester = state.pending_requests[username]
                if requester in state.users:
                    requester_socket = state.users[requester].get('socket')
                del state.pending_requests[username]
            targets_to_remove = []
            for target, requester in state.pending_requests.items():
                if requester == username:
                    targets_to_remove.append(target)
            for target in targets_to_remove:
                del state.pending_requests[target]
            del state.users[username]
    finally:
        state.users_lock.release()
    if partner_socket:
        utilities.send(partner_socket, 'chat_ended', {'message': 'Partner disconnected'})
    if requester_socket:
        utilities.send(requester_socket, 'chatrequest_result', {
            'message': 'declined', 'from': username, 'reason': 'User is offline'
        })
    if username:
        handlers.broadcast_user_list()


def handle_client(client):
    decoder = JSONDecoder()
    buffer = ""
    while True:
        try:
            raw = client.recv(4096)

            # client closed connection
            if not raw:
                username, _ = utilities.get_user_by_socket(client)
                print(f"Client socket closed by peer. username={username}")
                _cleanup_client(client)
                try:
                    client.close()
                except:
                    pass
                break

            try:
                if isinstance(raw, bytes):
                    buffer = buffer + raw.decode('utf-8')
                else:
                    message = str(raw)
            except Exception:
                # cant decode, skip
                continue

            while buffer:
                try:
                    data, end_index = decoder.raw_decode(buffer)
                    buffer = buffer[end_index:].lstrip()
                except json.JSONDecodeError:
                    break
                msg_type = data.get('type')
                payload = data.get('payload', {})
                if not msg_type:
                    continue
                try:
                    router.route(client, msg_type, payload)
                except:
                    continue

        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            _cleanup_client(client)
            try:
                client.close()
            except:
                pass
            break
