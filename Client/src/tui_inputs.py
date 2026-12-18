import tkinter as tk
import threading
from tkinter import messagebox, simpledialog, ttk

import handlers
import router
import state

try:
    import sv_ttk
except ImportError:
    sv_ttk = None

try:
    import pywinstyles
except ImportError:
    pywinstyles = None

root = None
setup_window = None
setup_entry = None
setup_label = None
setup_status = None
continue_button = None
setup_step = None
pending_pin = None
pending_db_password = None
retry_pin_only = False
main_window_ready = False

contacts_tree = None
chat_canvas = None
chat_cards_frame = None
chat_canvas_window = None
message_entry = None
send_button = None
end_button = None
status_label = None
peer_label = None
user_list_cache = []


def start(shutdown_function):
    global root
    root = tk.Tk()
    root.title("LAN Chat")
    root.geometry("900x600")
    root.minsize(720, 480)
    apply_theme()
    apply_windows_style(root)
    root.protocol("WM_DELETE_WINDOW", shutdown_function)
    build_main_window()
    center_window(root, 900, 600)
    root.after(40, process_incoming)
    root.after(100, process_ui_events)
    root.after(150, show_setup_step, "pin", "")
    root.mainloop()


def apply_theme():
    # use sun valley when available and keep explicit dark widget colors
    if sv_ttk:
        sv_ttk.set_theme("dark")
    else:
        style = ttk.Style(root)
        style.theme_use("clam")

    style = ttk.Style(root)
    style.configure("TFrame", background="#202020")
    style.configure("TLabel", background="#202020", foreground="#f2f2f2")
    if sv_ttk:
        # keep the default sun valley treeview colors and only improve sizing
        style.configure(
            "Treeview",
            background="#1c1c1c",
            fieldbackground="#1c1c1c",
            foreground="#fafafa",
            rowheight=36
        )
        style.map(
            "Treeview",
            background=[("selected", "#292929")],
            foreground=[("selected", "#ffffff")]
        )
    else:
        style.configure(
            "Treeview",
            background="#252525",
            fieldbackground="#252525",
            foreground="#f2f2f2",
            borderwidth=0,
            rowheight=36
        )
        style.map(
            "Treeview",
            background=[("selected", "#164f78")],
            foreground=[("selected", "#ffffff")]
        )
    style.configure(
        "TEntry",
        fieldbackground="#2b2b2b",
        foreground="#f2f2f2",
        insertcolor="#ffffff",
        borderwidth=0,
        padding=7
    )
    style.configure(
        "TButton",
        background="#2d2d2d",
        foreground="#ffffff",
        borderwidth=1,
        padding=(12, 7)
    )
    style.map(
        "TButton",
        background=[("active", "#3b3b3b"), ("pressed", "#164f78"), ("disabled", "#252525")],
        foreground=[("disabled", "#777777")]
    )
    style.configure("TScrollbar", background="#303030", troughcolor="#202020", borderwidth=0)
    root.configure(background="#202020")

def apply_windows_style(window):
    if pywinstyles is None:
        return
    window.update_idletasks()
    try:
        pywinstyles.apply_style(window, "mica")
        pywinstyles.change_header_color(window, "#202020")
        pywinstyles.change_title_color(window, "#ffffff")
        pywinstyles.change_border_color(window, "#3b3b3b")
    except Exception:
        return


def build_main_window():
    global contacts_tree, chat_canvas, chat_cards_frame, chat_canvas_window, message_entry
    global send_button, end_button, status_label, peer_label
    root.columnconfigure(1, weight=1)
    root.columnconfigure(0, weight=0, minsize=230)
    root.rowconfigure(1, weight=1)

    title = ttk.Label(root, text="Local LAN Chat", font=("Segoe UI", 18, "bold"))
    title.grid(row=0, column=0, columnspan=2, sticky="w", padx=22, pady=(18, 8))
    status_label = ttk.Label(root, text="starting")
    status_label.grid(row=0, column=1, sticky="e", padx=22, pady=(18, 8))

    contacts_frame = ttk.Frame(root, padding=(18, 8, 12, 18))
    contacts_frame.grid(row=1, column=0, sticky="nsew")
    contacts_frame.rowconfigure(1, weight=1)
    contacts_frame.columnconfigure(0, weight=1)
    ttk.Label(contacts_frame, text="Contacts", font=("Segoe UI", 11, "bold")).grid(
        row=0, column=0, sticky="w", pady=(0, 8)
    )
    contacts_tree = ttk.Treeview(contacts_frame, show="tree", selectmode="browse", height=18)
    contacts_tree.grid(row=1, column=0, sticky="nsew")
    contacts_tree.bind("<<TreeviewSelect>>", select_contact)
    contacts_tree.bind("<Button-3>", open_contact_menu)

    chat_frame = ttk.Frame(root, padding=(8, 8, 18, 18))
    chat_frame.grid(row=1, column=1, sticky="nsew")
    chat_frame.rowconfigure(1, weight=1)
    chat_frame.columnconfigure(0, weight=1)
    peer_label = ttk.Label(chat_frame, text="Select a contact", font=("Segoe UI", 12, "bold"))
    peer_label.grid(row=0, column=0, sticky="w", pady=(0, 10))

    chat_area = ttk.Frame(chat_frame)
    chat_area.grid(row=1, column=0, sticky="nsew")
    chat_area.rowconfigure(0, weight=1)
    chat_area.columnconfigure(0, weight=1)
    chat_canvas = tk.Canvas(
        chat_area,
        background="#202020",
        highlightthickness=0,
        borderwidth=0
    )
    chat_canvas.grid(row=0, column=0, sticky="nsew")
    chat_scrollbar = ttk.Scrollbar(chat_area, orient="vertical", command=chat_canvas.yview)
    chat_scrollbar.grid(row=0, column=1, sticky="ns", padx=(8, 0))
    chat_canvas.configure(yscrollcommand=chat_scrollbar.set)
    chat_cards_frame = tk.Frame(chat_canvas, background="#202020")
    chat_canvas_window = chat_canvas.create_window(
        (0, 0), window=chat_cards_frame, anchor="nw"
    )
    chat_cards_frame.bind("<Configure>", update_chat_scrollregion)
    chat_canvas.bind("<Configure>", resize_chat_cards)
    chat_canvas.bind_all("<MouseWheel>", scroll_chat_cards)

    message_frame = ttk.Frame(chat_frame, padding=(0, 12, 0, 0))
    message_frame.grid(row=2, column=0, sticky="ew")
    message_frame.columnconfigure(0, weight=1)
    message_entry = ttk.Entry(message_frame, state="disabled")
    message_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10), ipady=5)
    message_entry.bind("<Return>", send_message_from_entry)
    send_button = ttk.Button(message_frame, text="Send", command=send_message_from_entry, state="disabled")
    send_button.grid(row=0, column=1, padx=(0, 8), ipadx=8, ipady=3)
    end_button = ttk.Button(message_frame, text="End", command=end_current_chat, state="disabled")
    end_button.grid(row=0, column=2, ipadx=6, ipady=3)


def show_setup_step(step, status_message=""):
    global setup_window, setup_entry, setup_label, setup_status, continue_button, setup_step
    setup_step = step
    if setup_window:
        setup_window.grab_release()
        setup_window.destroy()
    setup_window = tk.Toplevel(root)
    setup_window.title("LAN Chat setup")
    setup_window.configure(background="#202020")
    setup_window.resizable(False, False)
    setup_window.transient(root)
    setup_window.grab_set()
    setup_window.lift()
    setup_window.focus_force()
    apply_windows_style(setup_window)
    setup_window.protocol("WM_DELETE_WINDOW", close_window)
    frame = ttk.Frame(setup_window, padding=26)
    frame.grid(row=0, column=0)
    ttk.Label(frame, text="LAN Chat", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w")
    setup_label = ttk.Label(frame, text=setup_prompt(step), wraplength=320)
    setup_label.grid(row=1, column=0, sticky="w", pady=(12, 8))
    if step == "pin" or step == "mysql":
        mask = "*"
    else:
        mask = ""
    setup_entry = ttk.Entry(frame, width=38, show=mask)
    setup_entry.grid(row=2, column=0, sticky="ew")
    setup_entry.bind("<Return>", continue_setup)
    setup_status = ttk.Label(frame, text=status_message)
    setup_status.grid(row=3, column=0, sticky="w", pady=(8, 0))
    continue_button = ttk.Button(frame, text="Continue", command=continue_setup)
    continue_button.grid(
        row=4, column=0, sticky="e", pady=(18, 0), ipadx=8, ipady=3
    )
    setup_window.update_idletasks()
    center_window(setup_window, setup_window.winfo_width(), setup_window.winfo_height())
    setup_entry.focus_set()


def center_window(window, width, height):
    screen_width = window.winfo_screenwidth()
    screen_height = window.winfo_screenheight()
    left = int((screen_width - width) / 2)
    top = int((screen_height - height) / 2)
    if left < 0:
        left = 0
    if top < 0:
        top = 0
    window.geometry(str(width) + "x" + str(height) + "+" + str(left) + "+" + str(top))


def setup_prompt(step):
    if step == "pin":
        return "Enter your key-file PIN."
    if step == "ip":
        return "Enter the server IP address."
    if step == "port":
        return "Enter the server port."
    if step == "mysql":
        return "Enter the local MySQL password. Leave blank if your account has no password."
    return "Choose the public display name other users will see."


def continue_setup(event=None):
    global pending_pin, pending_db_password, retry_pin_only
    value = setup_entry.get()
    if setup_step != "mysql" and not value.strip():
        setup_status.config(text="Please enter a value.")
        return
    if setup_step != "mysql":
        value = value.strip()
    if setup_step == "pin":
        pending_pin = value
        if retry_pin_only:
            retry_pin_only = False
            start_key_loading()
        else:
            show_setup_step("ip")
    elif setup_step == "ip":
        handlers.handle_server_ip(value)
        show_setup_step("port")
    elif setup_step == "port":
        try:
            int(value)
        except ValueError:
            setup_status.config(text="Enter a valid server port number.")
            return
        show_loading("connecting to server")
        handlers.handle_server_port(value)
    elif setup_step == "mysql":
        pending_db_password = value
        start_key_loading()
    else:
        handlers.register_display_name(value)
        show_loading("registering identity")


def show_loading(message):
    if setup_window:
        setup_label.config(text=message)
        setup_entry.delete(0, tk.END)
        setup_entry.config(state="disabled")
        setup_status.config(text="please wait")
        continue_button.config(state="disabled")


def start_key_loading():
    setup_thread = threading.Thread(
        target=load_keys_in_background,
        args=(pending_pin, pending_db_password),
        daemon=True
    )
    setup_thread.start()
    show_loading("preparing local keys and history")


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
        except (KeyError, TypeError, ValueError) as error:
            state.ui_events.put({"type": "error", "payload": {"message": "malformed server message: " + str(error)}})
        count = count + 1
    root.after(40, process_incoming)


def process_ui_events():
    global pending_pin, pending_db_password, retry_pin_only
    while not state.ui_events.empty():
        event = state.ui_events.get()
        event_type = event.get("type")
        payload = event.get("payload", {})
        if event_type == "connection_ready":
            show_setup_step("mysql")
        elif event_type == "keys_ready":
            pending_pin = None
            pending_db_password = None
            show_setup_step("display_name")
        elif event_type == "database_error":
            pending_db_password = None
            show_setup_step("mysql", "MySQL setup failed: " + payload.get("message", "unknown error"))
        elif event_type == "setup_error":
            retry_pin_only = True
            pending_pin = None
            error_message = payload.get("message", "")
            if not error_message:
                error_message = "Could not unlock or prepare local keys. Try again."
            show_setup_step("pin", error_message)
        elif event_type == "connection_failed":
            error_message = payload.get("message", "Could not connect to server.")
            show_setup_step("ip", "Connection failed: " + error_message)
        elif event_type == "registration_result":
            if payload.get("message") == "ok":
                finish_setup()
                status_label.config(text="online")
        elif event_type == "user_list":
            update_contacts(payload.get("users", []))
            if not main_window_ready:
                finish_setup()
        elif event_type == "chat_started":
            status_label.config(text="chatting")
            peer_label.config(text=str(payload.get("with", "chat")))
            set_chat_controls(True)
            append_chat("secure chat ready", "status")
        elif event_type == "history_loaded":
            clear_chat()
            for message in payload.get("messages", []):
                if message.get("sender_id") == state.user_id:
                    append_chat(message.get("message", ""), "sent")
                else:
                    label = get_contact_label(message.get("sender_id"))
                    append_chat(message.get("message", ""), "received", label)
        elif event_type == "chat_message":
            append_chat(payload.get("message", ""), "received", get_contact_label(state.chat_partner))
        elif event_type == "chat_message_local":
            append_chat(payload.get("message", ""), "sent")
        elif event_type == "chat_status":
            if payload.get("request_finished"):
                status_label.config(text="online")
            append_chat(payload.get("message", ""), "status")
        elif event_type == "chat_request":
            ask_chat_request(payload)
        elif event_type == "chat_ended":
            status_label.config(text="online")
            set_chat_controls(False)
            peer_label.config(text="Select a contact")
            append_chat(payload.get("message", "Chat ended"), "status")
        elif event_type == "error":
            show_error(payload.get("message", "error"))
        elif event_type == "connection_lost":
            status_label.config(text="offline")
            set_chat_controls(False)
            show_error("Disconnected from server.")
    root.after(100, process_ui_events)


def load_keys_in_background(pin, db_password):
    handlers.load_or_create_keys(pin, db_password)


def finish_setup():
    global main_window_ready
    main_window_ready = True
    if setup_window:
        setup_window.grab_release()
        setup_window.destroy()
    root.deiconify()
    root.lift()


def update_contacts(users):
    global user_list_cache
    user_list_cache = users
    contacts_tree.delete(*contacts_tree.get_children())
    for user in users:
        peer_id = user.get("user_id", "")
        label = user.get("display_name", peer_id)
        if peer_id in state.contacts:
            label = state.contacts[peer_id].get("label", label)
        contacts_tree.insert("", "end", iid=peer_id, text=label + "  " + peer_id[:12])


def select_contact(event=None):
    selected = contacts_tree.selection()
    if not selected:
        return
    peer_id = selected[0]
    handlers.load_peer_history(peer_id)
    if state.current_state == state.ClientState.IDLE:
        handlers.initiate_chat(peer_id)
        status_label.config(text="requesting chat")


def open_contact_menu(event):
    selected = contacts_tree.identify_row(event.y)
    if not selected:
        return
    contacts_tree.selection_set(selected)
    nickname = simpledialog.askstring("Local nickname", "Name this contact:", parent=root)
    if nickname is not None:
        handlers.set_peer_nickname(selected, nickname.strip())
        update_contacts(user_list_cache)


def ask_chat_request(payload):
    show_chat_request(payload.get("from"))


def show_chat_request(peer_id):
    contact = state.contacts.get(peer_id, {})
    label = contact.get("label", peer_id)
    accepted = messagebox.askyesno("Chat request", str(label) + " wants to chat.", parent=root)
    if accepted:
        handlers.respond_to_chat_request(peer_id, "yes")
    else:
        handlers.respond_to_chat_request(peer_id, "no")


def send_message_from_entry(event=None):
    text = message_entry.get().strip()
    if not text or state.chat_session is None:
        return
    message_entry.delete(0, tk.END)
    handlers.send_chat_message(text)


def end_current_chat():
    handlers.end_chat()


def set_chat_controls(enabled):
    if enabled:
        message_entry.config(state="normal")
        send_button.config(state="normal")
        end_button.config(state="normal")
    else:
        message_entry.config(state="disabled")
        send_button.config(state="disabled")
        end_button.config(state="disabled")


def clear_chat():
    for child in chat_cards_frame.winfo_children():
        child.destroy()
    chat_canvas.yview_moveto(0)


def update_chat_scrollregion(event=None):
    chat_canvas.configure(scrollregion=chat_canvas.bbox("all"))


def resize_chat_cards(event):
    chat_canvas.itemconfigure(chat_canvas_window, width=event.width)


def scroll_chat_cards(event):
    chat_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


def get_contact_label(peer_id):
    contact = state.contacts.get(peer_id, {})
    return contact.get("label") or peer_id or "peer"


def append_chat(message, kind, label=None):
    if kind == "sent":
        card_background = "#2f60d8"
        text_color = "#ffffff"
        card_anchor = "e"
        prefix = "you"
    elif kind == "received":
        card_background = "#292929"
        text_color = "#fafafa"
        card_anchor = "w"
        prefix = label or "peer"
    elif kind == "history":
        card_background = "#292929"
        text_color = "#fafafa"
        card_anchor = "w"
        prefix = "history"
    else:
        card_background = "#1c1c1c"
        text_color = "#bdbdbd"
        card_anchor = "center"
        prefix = ""

    card = tk.Frame(
        chat_cards_frame,
        background=card_background,
        highlightbackground="#3d3d3d",
        highlightcolor="#57c8ff",
        highlightthickness=1,
        padx=12,
        pady=8
    )
    card.pack(fill="x", padx=10, pady=5, anchor=card_anchor)
    if prefix:
        card_text = prefix + ": " + str(message)
    else:
        card_text = str(message)
    tk.Label(
        card,
        text=card_text,
        background=card_background,
        foreground=text_color,
        justify="left",
        anchor="w",
        wraplength=520,
        font=("Segoe UI", 10)
    ).pack(anchor="w")
    chat_canvas.update_idletasks()
    chat_canvas.configure(scrollregion=chat_canvas.bbox("all"))
    chat_canvas.yview_moveto(1.0)


def show_error(message):
    messagebox.showerror("LAN Chat", str(message), parent=root)


def close_window():
    if root:
        root.destroy()
