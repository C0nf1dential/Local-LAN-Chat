import threading
from enum import Enum
import queue

class ClientState(Enum):
    REGISTERING = 0
    IDLE = 1
    CHATTING = 2
    
current_state = ClientState.REGISTERING
pendingUsername = None
server_ip = None
server = None
connection_ready = threading.Event()
current_user = None
chat_partner = None
identity_private_key = None
identity_public_bytes = None
user_id = None
storage_key = None
database = None
display_name = None
contacts = {}
chat_session = None
pending_handshake = None
chat_role = None
shutdown_event = threading.Event()
incoming = queue.Queue()
ui_events = queue.Queue()
connection_lost = False
