import state
import json
import threading

socket_locks = {}
socket_locks_lock = threading.Lock()


def get_socket_from_user(target):
    if isinstance(target, str):
        state.users_lock.acquire()
        try:
            info = state.users.get(target)
            if not info:
                return None
            return info.get('socket')
        finally:
            state.users_lock.release()
    return target

def send(target, msg_type, payload):
    sock = get_socket_from_user(target)
    if not sock:
        return False
    data = json.dumps({'type': msg_type, 'payload': payload})
    try:
        with socket_locks_lock:
            if sock not in socket_locks:
                socket_locks[sock] = threading.Lock()
            send_lock = socket_locks[sock]
        with send_lock:
            sock.sendall(data.encode())
        return True
    except:
        return False

def send_error(target, error_code, details=None):
    payload = {"error": error_code}
    if details is not None:
        payload['details'] = details
    send(target, 'error', payload)


def get_user_by_socket(client):
    state.users_lock.acquire()
    try:
        for username, info in state.users.items():
            if info.get('socket') == client:
                return username, info.copy()
    finally:
        state.users_lock.release()
    return None, None
