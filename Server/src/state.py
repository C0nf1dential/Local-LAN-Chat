from enum import Enum
import threading
users = {}
users_lock = threading.RLock()
pending_requests = {}
class ClientState(Enum):
    REGISTERING = 0
    IDLE = 1
    CHATTING = 2
