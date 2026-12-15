import tkinter as tk
import state
import utilities
import handlers
import router

root = None
entry = None
prompt_label = None
pending_input_callback = None
input_action = None
shutdown_callback = None
requested_entry_state = "disabled"


def start(shutdown_function):
    global root, entry, prompt_label
    global shutdown_callback
    shutdown_callback = shutdown_function

    root = tk.Tk()
    root.title("LAN Chat Input")
    root.configure(bg="#ffffff") 

    prompt_label = tk.Label(root, text="Disabled", font=("Cascadia Code", 12))
    prompt_label.grid(row=0, column=0, padx=(10, 2), pady=20)

    entry = tk.Entry(root, font=("Cascadia Code", 12), borderwidth=0, state = "disabled")
    entry.grid(row=0, column=1, padx=2, pady=20)
    entry.focus()#enter data right away
    entry.bind("<Return>", on_enter)

    root.protocol("WM_DELETE_WINDOW", shutdown_callback)
    
    root.after(40, process_incoming)
    root.after(100, process_ui_events)
    root.mainloop()

def process_incoming():
    count = 0
    while count < 25 and not state.incoming.empty():
        message = state.incoming.get()
        if message is None:
            if not state.connection_lost:
                state.connection_lost = True
                state.ui_events.put({"type": "connection_lost", "payload": {}})
            break
        try:
            router.route(message["type"], message["payload"])
        except (KeyError, TypeError):
            print("Malformed message from server:", message)
        count = count + 1
    root.after(40, process_incoming)

def close_window():
    if root:
        root.destroy()

def on_enter(event): #event based callback system because i got fed up with dealing with these blocking functions
    global pending_input_callback
    text = entry.get().strip() # type: ignore
    if not text:
        return

    entry.delete(0, tk.END) # type: ignore
    
    # Check for end chat keyword
    if text.lower() == "end()" and state.current_state == state.ClientState.CHATTING:
        handlers.end_chat()
        return
    
    if pending_input_callback:
        callback = pending_input_callback
        if not state.current_state == state.ClientState.CHATTING:
            pending_input_callback = None
            set_enabled(False) #turns textbox off once done, but keeps on for chat
        callback(text) #!!!!!!!!!!!! crazy system dawg
    elif input_action:
        handle_input_action(text)

def handle_input_action(text):
    global input_action
    action = input_action.get("action")
    username = input_action.get("username")
    input_action = None
    if action == "server_ip":
        handlers.handle_server_ip(text)
    elif action == "server_port":
        handlers.handle_server_port(text)
    elif action == "pin":
        handlers.load_or_create_keys(text)
    elif action == "display_name":
        handlers.register_display_name(text)
    elif action == "chat_response":
        handlers.respond_to_chat_request(username, text)
    elif action == "user_selection":
        handle_username_selection(text)


def set_enabled(enabled):
    global root, prompt_label, requested_entry_state
    if enabled:
        requested_entry_state = "normal"
    else:
        requested_entry_state = "disabled"#enables/disables
        prompt_label.config(text="") #changes label based on context ts tuff
    root.after(0, apply_entry_state)

def apply_entry_state():
    entry.config(state=requested_entry_state)

def request_input(callback, prompt=""):
    global pending_input_callback, prompt_label
    pending_input_callback = callback
    prompt_label.config(text=prompt)
    set_enabled(True)

def process_ui_events():
    global input_action, showingList, pending_input_callback
    while not state.ui_events.empty():
        event = state.ui_events.get()
        event_type = event.get("type")
        payload = event.get("payload", {})
        if event_type == "input_prompt":
            input_action = {"action": payload.get("action"), "username": payload.get("username")}
            prompt_label.config(text=payload.get("prompt", ""))
            set_enabled(True)
        elif event_type == "registration_result":
            if payload.get("message") == "ok":
                print("Registration successful! Welcome, " + str(payload.get("username")))
            else:
                ShowError("Username already taken. try another.")
                handlers.prompt_for_registration()
        elif event_type == "user_list":
            ShowUsersList(payload.get("users", []))
        elif event_type == "user_list_refresh":
            showingList = False
            ShowUsersList(userLcached)
        elif event_type == "chat_started":
            start_chat(payload.get("with"))
            DisplayChat("Chat started with " + str(payload.get("with")) + ". Type messages to send.")
        elif event_type == "chat_message" or event_type == "chat_message_local":
            DisplayChat(str(payload.get("message", "")))
        elif event_type == "history_loaded":
            for history_message in payload.get("messages", []):
                DisplayChat(str(history_message.get("message", "")))
        elif event_type == "chat_ended":
            showingList = False
            pending_input_callback = None
            DisplayChat("Chat ended. You will now see the user list.")
        elif event_type == "error":
            ShowError(payload.get("message", ""))
        elif event_type == "connection_lost":
            set_enabled(False)
            ShowError("Disconnected from server.")
    root.after(100, process_ui_events)

showingList = False
userLcached = []
def ShowUsersList(userlist):
    global showingList, userLcached

    if not showingList:
        showingList = True
        if not userlist:
            print("\n[No other users available yet]")
        else:
            print("\nAvailable users to chat with:")
            for user in userlist:
                print("    -" + user.get("display_name", "") + " [" + user.get("user_id", "")[:12] + "]")
        userLcached = userlist
        global input_action
        input_action = {"action": "user_selection"}
        prompt_label.config(text="Select user: ")
        set_enabled(True)

    else: #list is already printed
        if userlist != userLcached:
            print("[User list updated]")
            userLcached = userlist

def handle_username_selection(username):
    global showingList
    showingList = False
    # Validate that the selected username exists in the cached list
    available = False
    selected_user_id = None
    for user in userLcached:
        if username == user.get("user_id") or username == user.get("display_name"):
            available = True
            selected_user_id = user.get("user_id")
            break
    if not available:
        print(f"[ERROR] User '{username}' is not available in the list")
        request_input(handle_username_selection, "Select user: ")
        return
    
        handlers.initiate_chat(selected_user_id)

def ShowError(message):
    print(f"[ERROR] {message}")

def start_chat(chat_partner):
    global prompt_label, showingList, pending_input_callback
    showingList = False  # Exit user selection mode
    pending_input_callback = send_chat_text
    prompt_label.config(text=f"Chat with {chat_partner}:")
    set_enabled(True)

def DisplayChat(message):
    print(f"[MSG] {message}")

def send_chat_text(message):
    handlers.send_chat_message(message)
