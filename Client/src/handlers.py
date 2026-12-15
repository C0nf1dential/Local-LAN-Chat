import threading
import state
import utilities
import e2ee


#to server
def prompt_for_server_info():
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter server IP address: ", "action": "server_ip"}})

def handle_server_ip(ip_address):
    state.server_ip = ip_address
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter server port: ", "action": "server_port"}})

def handle_server_port(port_str):
    try:
        port = int(port_str)
        import clientmain
        clientmain.connect(state.server_ip, port)
        # only prompt for registration if connection was established
        if state.connection_ready.is_set():#maybe in the future i might make this asynchronous so lets keep the check
            # start the receive thread now that connection is ready, there, you can now pause your hair loss over this issue omg
            state.receive_thread = threading.Thread(target=clientmain.receive, daemon=True)
            state.receive_thread.start()
            prompt_for_registration()
    except ValueError: #beautiful error handling from advaith
        show_error("Port must be a valid number")
        handle_server_ip(state.server_ip)

def show_server_connection_error(error_msg):
    show_error(f"Failed to connect to server: {error_msg}")
    prompt_for_server_info()


def prompt_for_registration():
    if state.current_state != state.ClientState.REGISTERING:
        return
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": "Enter username to register: ", "action": "registration"}})

def submit_registration(username):
    if state.current_state != state.ClientState.REGISTERING:
        return
    
    if not username or len(username.strip()) == 0:
        show_error("Username cannot be empty")
        prompt_for_registration()
        return
    
    state.pendingUsername = username
    utilities.send("register", {"username": username})

def initiate_chat(target_user): #i mean send chatrequest
    utilities.send("chatrequest", {"target": target_user})


def send_chat_message(message):
    encrypted = e2ee.encrypt(message)#not implemented yet
    # risplay message immediately on sender side
    state.ui_events.put({"type": "chat_message_local", "payload": {"message": f"You: {message}"}})
    utilities.send("chat", {"message": encrypted})


def end_chat():
    if state.current_state != state.ClientState.CHATTING:
        return
    partner = state.chat_partner
    utilities.send("chat_end", {"message": "ended"})
    state.ui_events.put({"type": "chat_message_local", "payload": {"message": f"Chat with '{partner}' ended."}})


def handle_chat_request(payload): #incomung
    from_user = payload.get("from")
    prompt = f"User '{from_user}' wants to chat. Accept? (yes/no): "
    state.ui_events.put({"type": "input_prompt", "payload": {"prompt": prompt, "action": "chat_response", "username": from_user}})

def _handle_chat_request_response(from_user, response): 
    response = response.lower().strip()
    if response == "yes":
        utilities.send("chatrequest_result", {"message": "accepted", "to": from_user})
    else:
        utilities.send("chatrequest_result", {"message": "declined", "to": from_user})
        state.ui_events.put({"type": "user_list_refresh", "payload": {}})


def handle_chat_accepted(partner):
    state.current_state = state.ClientState.CHATTING
    state.chat_partner = partner
    state.ui_events.put({"type": "chat_started", "payload": {"with": partner}})

def handle_chat_request_result(payload):
    message = payload.get("message")
    requester = payload.get("from")
    
    if message == "accepted":
        # Don't transition here; wait for chat_started to avoid conflicting with responder's transition
        state.ui_events.put({"type": "chat_message_local", "payload": {"message": f"Chat with '{requester}' has been accepted!"}})
    elif message == "declined":
        reason = payload.get("reason", "")
        if reason:
            state.ui_events.put({"type": "chat_message_local", "payload": {"message": f"Chat request to '{requester}' was declined: {reason}"}})
        else:
            state.ui_events.put({"type": "chat_message_local", "payload": {"message": f"Chat request to '{requester}' was declined. You can try another user."}})
        # Reset showingList flag so next ShowUsersList call will re-enable input
        state.ui_events.put({"type": "user_list_refresh", "payload": {}})

#from server

def display_chat_message(payload):
    message = e2ee.decrypt(payload["message"])
    state.ui_events.put({"type": "chat_message", "payload": {"message": message}})


def show_registration_error(error_msg="Username already taken"):
    show_error(error_msg)
    prompt_for_registration()

def show_user_list(users):
    state.ui_events.put({"type": "user_list", "payload": {"users": users}})

def show_error(message):
    state.ui_events.put({"type": "error", "payload": {"message": message}})
