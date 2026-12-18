# Client UI Interface Guide

This guide describes how the Tkinter UI connects to the current client logic. The UI displays information and collects user actions. It does not perform networking, key handling, encryption, or database queries directly.

## Main flow

1. `clientmain.main()` registers `connect_async` as the connection callback and starts `tui_inputs.start()` on Tk's main thread.
2. The current UI shows popups in this order: PIN, server IP, server port, and public display name. After connecting, the client loads or creates local keys and MySQL tables, then registers.
3. `clientmain.receive()` reads server data on a worker thread and puts decoded messages into `state.incoming`.
4. The UI must poll `state.incoming` with `root.after()` and call `router.route(message["type"], message["payload"])` on Tk's main thread. The router and handlers then put display events into `state.ui_events`.
5. The UI must also poll `state.ui_events` with `root.after()` and update widgets on Tk's main thread.

The setup dialog follows the agreed PIN, server IP, server port, display name, and loading sequence.

## UI actions

Call these functions from a UI event handler. Inputs are regular strings or the values described below.

| Function | Input | Effect |
| --- | --- | --- |
| `handlers.handle_server_ip(ip)` | Server IP text | Stores the address and queues a port prompt event. |
| `handlers.handle_server_port(port)` | Port text | Converts the port to a number and starts the registered connection callback. |
| `handlers.load_or_create_keys(pin, db_password)` | PIN and local MySQL password | Opens or creates keys, opens local MySQL, then queues `keys_ready`. |
| `handlers.register_display_name(name)` | Public display name | Sends fingerprint, public identity key, and display name to the server. |
| `handlers.initiate_chat(peer_id)` | Peer fingerprint | Sends a chat request to that identity. |
| `handlers.respond_to_chat_request(peer_id, answer)` | Peer fingerprint and `yes` or `no` | Accepts or declines the incoming request. |
| `handlers.send_chat_message(text)` | Message text | Encrypts, sends, and saves the message locally. It does nothing until the secure session is ready. |
| `handlers.end_chat()` | None | Requests that the server end the active chat. |
| `handlers.set_peer_nickname(peer_id, nickname)` | Fingerprint and nickname (empty string clears override) | Saves the local label override. |
| `handlers.load_peer_history(peer_id)` | Peer fingerprint | Queues that peer's decrypted local history for display. |
| `clientmain.graceful_shutdown()` | None | Closes the connection and UI. Use as the window-close callback. |

The UI should not set `state.current_state`, `state.chat_partner`, `state.chat_session`, or `state.contacts` itself. Those are owned by client message handling.

## UI event queue

Read each event as a dictionary with `type` and `payload` keys. Event payloads currently used by the client are:

| Type | Payload | UI response |
| --- | --- | --- |
| `connection_ready` | Empty object | Connection succeeded; load or create local keys and history. |
| `keys_ready` | Empty object | Keys and database are ready; ask for a display name and register. |
| `setup_error` | `message` | Show the setup error and let the user retry the PIN. |
| `database_error` | `message` | Show the MySQL error and let the user retry the password. |
| `connection_failed` | `message` | Show the connection error and return to server address entry. |
| `chat_request` | `from`: peer fingerprint | Ask the user to accept or decline the incoming request. |
| `registration_result` | `message`, `user_id` | Show registration success. |
| `user_list` | `users`: list of `{user_id, display_name}` | Replace or update the peer list. Use `user_id` as the action target. |
| `user_list_refresh` | Empty object | Refresh or re-render the current peer list. |
| `chat_started` | `with`: display label | Open the conversation after keys are derived. |
| `history_loaded` | `peer_id`, `messages`: list of message records | Display saved messages. Each record has `sender_id`, `recipient_id`, `message`, and `created_at`. |
| `chat_message` | `message` | Display an incoming decrypted message. |
| `chat_message_local` | `message` | Display a local status or the sender's own message. |
| `chat_ended` | `partner`, `message` | Close the active conversation and return to the peer list. |
| `error` | `message` | Show an error or status dialog/banner. |
| `connection_lost` | Empty object | Show disconnected state and disable chat actions. |

Events are handled directly by the UI and rendered in widgets; there is no prompt-action compatibility event.

## Client state reference

These values live in `Client/src/state.py`.

| Variable | Meaning | UI guidance |
| --- | --- | --- |
| `current_state` | `REGISTERING`, `IDLE`, or `CHATTING` | Read to enable or disable actions. Do not change it. |
| `current_user` | Registered fingerprint | Display as account details if useful; do not use a display name as identity. |
| `user_id` | This client's SHA-256 public-key fingerprint | Stable local identity ID. |
| `display_name` | This client's current public label | Editable on registration/reconnection. |
| `chat_partner` | Fingerprint of the active peer | Use `contacts` to get its display label. |
| `contacts` | Map from fingerprint to identity key and local display label | Read-only for UI rendering; use the nickname action to change a label. |
| `chat_session` | Ephemeral directional keys and session ID, or `None` | Internal security state; never display or modify. |
| `pending_handshake` | Temporary handshake values, or `None` | Internal security state; never display or modify. |
| `connection_lost` | Whether the receive loop ended | Read to show disconnected status. |
| `ui_events` | Queue of display events | Consume on Tk's main thread. |
| `incoming` | Queue of decoded server messages | Consume and route on Tk's main thread. |

Other state values (`identity_private_key`, `storage_key`, `database`, `server`, `connection_ready`, and `shutdown_event`) are for client internals and should not be accessed by widgets.

## Network message names

The client and server exchange JSON objects with `type` and `payload`. The UI should use handler functions rather than sending these directly.

| Type | Direction | Purpose |
| --- | --- | --- |
| `register` | Client to server | Register fingerprint, identity public key, and public display name. |
| `register_result` | Server to client | Report registration success. |
| `user_list` | Server to client | Send available identities and display labels. |
| `chatrequest` | Both directions | Ask a peer to start a chat. |
| `chatrequest_result` | Both directions | Accept or decline a request. |
| `chat_started` | Server to both clients | Confirm accepted chat and trigger the handshake. |
| `key_exchange` | Client through server to peer | Relay signed ephemeral-key handshake steps. |
| `chat` | Client through server to peer | Relay encrypted message payloads. |
| `chat_end` / `chat_ended` | Client request / server notice | End the active chat. |
| `error` | Server to client | Report a rejected or invalid request. |

## Important current limitations

- MySQL must already be running locally. Configure `LAN_CHAT_DB_HOST`, `LAN_CHAT_DB_PORT`, `LAN_CHAT_DB_USER`, `LAN_CHAT_DB_PASSWORD`, and `LAN_CHAT_DB_NAME` before opening the UI.
- The Sun Valley theme is optional at runtime if `sv-ttk` has not yet been installed; the UI falls back to normal ttk styling.
- On Windows, `pywinstyles` optionally adds the Mica backdrop and matches the dark title bar to the Sun Valley theme. If it is unavailable or unsupported, the normal window style is used.
- Chat messages are shown as scrollable bordered cards. Sent, received, history, and status cards use different simple colors for quick reading.
- Contact rows use larger Fluent-style spacing and selection colors, while the message entry uses a padded dark bordered input container with an accent Send button.
- The message input is drawn inside a rounded dark canvas container; the entry remains a normal Tkinter input for simple handler wiring.
- The contacts Treeview keeps the default Sun Valley colors and selection style, with a fixed-width panel and larger rows for readable display names and fingerprints.
- If key loading fails, the setup popup shows the error and lets the user retry the PIN without repeating the server connection steps.
- The client files are still under active integration. Check the action names and event payloads against source before extending the GUI.
