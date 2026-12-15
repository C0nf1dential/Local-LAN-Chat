# Local LAN Chat: A Plain-Language Code Guide

This guide explains the code that is in the repository now. It is meant to help a student follow the program by reading one chapter at a time. It explains what each file and function does, who calls it, what state it uses, and what messages travel between computers.

## Chapter 1: The whole program in one picture

The project has two programs:

- The **client** runs for each person. It asks for setup information, keeps that person's keys and chat history, shows the user list, and encrypts and decrypts messages.
- The **server** waits for clients. It remembers which fingerprints are connected, forwards chat requests and encrypted data, and tells clients who is available.

Think of the server as a school reception desk. It knows which students are present and passes sealed envelopes between them. It should not be able to read the message inside an encrypted envelope.

The main data path is:

```text
client input
    -> client handlers
    -> client utilities.send
    -> TCP socket
    -> server handle_client
    -> server router
    -> server handlers
    -> peer's TCP socket
    -> peer receive queue
    -> peer router and handlers
    -> peer UI event queue
    -> UI display
```

For a received chat message, the client decrypts the network message, encrypts the readable text again for local history, saves it to MySQL, then asks the UI to display it.

## Chapter 2: The files and their jobs

### Client files

| File | Job |
| --- | --- |
| `Client/src/clientmain.py` | Starts the client, connects sockets, reads server data, and shuts down. |
| `Client/src/state.py` | Holds client-wide state, keys, queues, and connection flags. |
| `Client/src/handlers.py` | Implements client actions such as registering, asking for chats, and handling encryption. |
| `Client/src/router.py` | Takes a server message and sends it to the right client handler or UI event. |
| `Client/src/utilities.py` | Sends JSON messages through the client socket. |
| `Client/src/crypto_store.py` | Creates and protects keys, fingerprints identities, performs the handshake crypto, and encrypts messages/history. |
| `Client/src/history_db.py` | Opens local MySQL, pins contacts, saves encrypted message history, and loads it. |
| `Client/src/tui_inputs.py` | Current small Tkinter input window and temporary terminal-output adapter. It is not yet the planned Sun Valley chat GUI. |
| `Client/src/e2ee.py` | Old pass-through functions. They do not encrypt and are not used by the current chat handlers. |

### Server files

| File | Job |
| --- | --- |
| `Server/src/servermain.py` | Starts listening on port 6969 and starts a thread for each connected client. |
| `Server/src/state.py` | Holds the connected-user table, its lock, and pending chat requests. |
| `Server/src/handle_client.py` | Reads TCP data, rebuilds whole JSON messages, routes them, and cleans up disconnects. |
| `Server/src/router.py` | Decides whether a message is allowed for the user's current server state and selects a handler. |
| `Server/src/handlers.py` | Registers identities, broadcasts discovery, manages requests/state, and relays encrypted payloads. |
| `Server/src/utilities.py` | Finds users/sockets and sends complete messages safely. |

## Chapter 3: A normal first-time run

The current code's first-time flow is:

1. `clientmain.main()` sets a connection callback, puts a server-IP prompt into `state.ui_events`, and starts `tui_inputs.start()` on Tkinter's main thread.
2. The current input adapter asks for the server IP and port. It calls `handlers.handle_server_ip()` and `handlers.handle_server_port()`.
3. `handle_server_port()` calls the connection callback. The callback is `clientmain.connect_async()`, which starts `clientmain.connect()` on a worker thread so a slow connection does not freeze Tkinter.
4. `clientmain.connect()` opens the socket, starts `clientmain.receive()` in another thread, then calls `handlers.connection_succeeded()`.
5. The client asks for a PIN. `handlers.load_or_create_keys()` loads `~/.lan_chat/keys.json`; if it does not exist, it creates an Ed25519 identity key and a random local-history key and saves them encrypted with the PIN.
6. The client calculates its `user_id` as the SHA-256 hash of the raw Ed25519 public key. It opens the local MySQL database and creates the contacts and messages tables if needed.
7. The client asks for a public display name. `handlers.register_display_name()` sends the fingerprint, public key, and display name to the server.
8. The server checks that the fingerprint really matches the public key. If valid, it adds the user to its in-memory table, replies with `register_result`, and sends an updated `user_list`.
9. The client checks each discovered fingerprint against its public key, saves first-seen contacts in MySQL (TOFU), and sends a `user_list` UI event.

The MySQL connection uses environment values named `LAN_CHAT_DB_HOST`, `LAN_CHAT_DB_PORT`, `LAN_CHAT_DB_USER`, `LAN_CHAT_DB_PASSWORD`, and `LAN_CHAT_DB_NAME`. Defaults are localhost, port 3306, root, an empty password, and `lan_chat`.

## Chapter 4: The app's states

### Client state

The client state is in `Client/src/state.py` and uses `ClientState`:

| State | Meaning | Typical transition |
| --- | --- | --- |
| `REGISTERING` | This client has not completed server registration. | Startup begins here; successful `register_result` changes it to `IDLE`. |
| `IDLE` | Registered and not in a chat. | Can select an available peer or answer a chat request. |
| `CHATTING` | Server accepted a chat and handshake is taking place or complete. | `chat_started` moves here; `chat_ended` returns it to `IDLE`. |

The client UI should read these states to decide what controls to enable. The UI should not assign them directly. The actual code changes them in `Client/src/router.py` after server messages.

### Server state

Each record in `Server/src/state.py`'s `users` dictionary has:

- `socket`: the connection for that client.
- `state`: `IDLE` or `CHATTING`.
- `chat_with`: the other person's fingerprint, or `None`.
- `identity_pub`: the client's public identity key in base64 form.
- `display_name`: the public label shown during discovery.

`pending_requests` maps a target fingerprint to the requester fingerprint. The server protects changes to `users` and `pending_requests` with `users_lock`. Code acquires the lock, copies or changes needed data, releases it in `finally`, and then does socket sends outside the state lock.

### Client state variables

| Variable | Meaning and UI guidance |
| --- | --- |
| `current_state` | Client stage: registering, idle, or chatting. Read it; do not change it from the UI. |
| `pendingUsername` | Leftover variable from the earlier username-based registration flow. The current identity registration does not use it. |
| `server_ip` | Address entered by the user. |
| `server` | Active client socket. Internal; UI should not use it. |
| `connection_ready` | Thread event saying the socket connected. Internal coordination. |
| `current_user` | Current registered fingerprint; currently the same value as `user_id`. |
| `chat_partner` | Fingerprint of the current peer. Look up its label in `contacts`. |
| `identity_private_key` | Ed25519 private key in memory. Never display or send it. |
| `identity_public_bytes` | This client's raw 32-byte Ed25519 public key. |
| `user_id` | SHA-256 fingerprint of `identity_public_bytes`; permanent identity ID. |
| `storage_key` | Random AES key used to protect local message history. Internal secret. |
| `database` | MySQL connection used by `history_db`. Internal. |
| `display_name` | Public name sent to the server for discovery. It is only a label, not identity. |
| `contacts` | In-memory map from peer fingerprint to pinned public key and shown label. MySQL stores the durable contact data. |
| `chat_session` | `None` before handshake completion; then holds peer ID, session ID, role, and directional AES keys. Internal secret state. |
| `pending_handshake` | Temporary values while the signed key exchange is unfinished. Internal secret state. |
| `chat_role` | Whether this client initiated or accepted the current chat. |
| `shutdown_event` | Tells the receive thread to stop. |
| `incoming` | Thread-safe queue of decoded server messages waiting for the UI/main Tk loop to route. |
| `ui_events` | Thread-safe queue of events the UI should display. |
| `connection_lost` | Flag used when the receive thread reports a disconnect. |

## Chapter 5: Queues and threads

The client has two queues, like two trays on a desk:

- `state.incoming` is the **network tray**. `clientmain.receive()` puts complete server messages here. `tui_inputs.process_incoming()` removes them and calls `router.route()` on Tkinter's main thread.
- `state.ui_events` is the **display tray**. Routers and handlers put prompts, user lists, messages, and errors here. `tui_inputs.process_ui_events()` removes them and updates the UI or prints them.

The client connection attempt runs in a worker thread. The socket receive loop runs in another worker thread. Tkinter's `mainloop()` runs on the main thread. The GUI should keep polling both queues with `root.after()` so widget changes happen on Tkinter's thread.

On the server, `servermain.start_server()` accepts sockets. Each connection gets a daemon thread running `handle_client.handle_client()`. Threads share `state.users`, so state reads and changes need the server lock. Per-socket send locks prevent two server threads from writing bytes to the same socket at once.

## Chapter 6: Client call points, function by function

### `clientmain.py`

- `handle_sigint(sig, frame)` is called when the process receives Ctrl+C. It calls `graceful_shutdown()`.
- `connect(server_ip, port)` is called by `connect_async()`. It opens the socket, saves it in `state.server`, starts the receive thread, and tells handlers that connection succeeded. On failure it calls `handlers.connection_failed()`.
- `connect_async(server_ip, port)` is registered by `main()` as the connection callback. It starts `connect()` in a worker thread.
- `receive()` is started by `connect()`. It reads socket bytes, buffers incomplete JSON, extracts complete JSON objects, and puts them in `state.incoming`. When the connection ends, it puts `None` in the queue to signal disconnect.
- `graceful_shutdown()` is used for window close and Ctrl+C. It sets the shutdown flag, closes the socket, joins the receive thread, and closes the window.
- `main()` wires the connection callback, asks handlers to start server setup, and starts the current Tk adapter.

### `handlers.py`

- `set_connection_callback(callback)` is called by `clientmain.main()`. It stores the function used to start a connection.
- `prompt_for_server_info()` starts setup by queuing a server-IP prompt. Called by `clientmain.main()` and after connection failure.
- `handle_server_ip(ip_address)` stores the address and queues a port prompt. Called by the UI.
- `handle_server_port(port_str)` checks the port and calls the registered connection callback. Called by the UI.
- `connection_succeeded()` queues the PIN prompt. Called after `clientmain.connect()` succeeds.
- `load_or_create_keys(pin)` loads or creates keys, opens MySQL, creates tables, calculates the local fingerprint, and queues a display-name prompt. Called by the UI after the PIN prompt.
- `register_display_name(display_name)` checks the label and sends the registration message. Called by the UI after the display-name prompt.
- `initiate_chat(target_user)` records the initiator role and peer ID, then sends `chatrequest`. Called when the user chooses a peer.
- `send_chat_message(message)` selects the correct outgoing direction key, encrypts and sends the message, saves readable text encrypted at rest, and queues a local display event. Called by the chat input control.
- `end_chat()` sends `chat_end` when the client is in `CHATTING`. Called by the end-chat control or the legacy `end()` input shortcut.
- `handle_chat_request(payload)` receives a request from `router.route()`, finds the peer label, and queues an accept/decline prompt.
- `respond_to_chat_request(from_user, response)` is called by the UI. It sets responder role and sends accept or decline.
- `handle_chat_request_result(payload)` turns a declined or accepted result into display events. Called from `router.route()`.
- `begin_handshake(peer_id, role)` creates a fresh X25519 key. For an initiator, it also makes the session nonce and sends an offer. Called when `chat_started` arrives; it is also called while responding to an offer.
- `handle_key_exchange(payload)` handles offer, response, and finish steps. Called from `router.route()` for `key_exchange`. It checks signatures, derives directional keys, and starts history display after a successful handshake.
- `show_chat_history(peer_id)` loads and decrypts local history, then queues history and chat-started events. Called when the handshake completes; also exposed for a history control.
- `set_peer_nickname(peer_id, nickname)` saves a local name override and updates the in-memory label. Intended for the future GUI.
- `load_peer_history(peer_id)` is a small public call point for reloading that peer's history; it calls `show_chat_history()`.
- `receive_chat_message(payload)` checks session and sender IDs, decrypts, stores history, and queues a display event. Called from `router.route()` for `chat`.
- `show_error(message)` adds an error event for the UI. Used by setup, registration, and handshake failures.
- `connection_failed(error_message)` queues an error and restarts the server-address prompt. Called by `clientmain.connect()` when connection fails.

### `router.py`

- `route(msg_type, payload)` is called by the UI's incoming-queue pump for every server message.
- A successful `register_result` changes the client to `IDLE` and queues a registration event.
- A `user_list` is fingerprint-checked, TOFU-pinned in MySQL, copied into `state.contacts`, and sent to the UI.
- A `chatrequest` calls `handlers.handle_chat_request()`.
- A `chatrequest_result` calls `handlers.handle_chat_request_result()`.
- A `chat_started` changes state to `CHATTING` and calls `handlers.begin_handshake()`.
- `key_exchange` calls `handlers.handle_key_exchange()`.
- `chat` calls `handlers.receive_chat_message()`.
- `chat_ended` clears session data, returns state to `IDLE`, and queues a UI event.
- An `error` message becomes a UI error event.

### `utilities.py` on the client

- `send(msg_type, payload)` wraps the values in a JSON object and writes the bytes to `state.server`. Handlers use it for all client-to-server messages.
- `compareLists(old, new)` compares two ordinary lists. It is leftover from the earlier user-list UI and is not needed by the current list display.

### `crypto_store.py`

- `key_file_path()` returns the user's `.lan_chat/keys.json` path. Called by key-file operations.
- `keys_exist()` checks whether that path already exists. Called by `load_or_create_keys()`.
- `public_key_bytes(private_key)` derives the Ed25519 public key in raw-byte format. Used to calculate identity IDs and register.
- `fingerprint_from_public_bytes(public_bytes)` returns the SHA-256 hex ID.
- `encode_bytes(value)` and `decode_bytes(value)` convert binary values to/from base64 for JSON messages and storage.
- `derive_pin_key(pin, salt)` runs PBKDF2-HMAC-SHA256 to make the AES key that protects the key file.
- `save_keys(pin, identity_private_key, storage_key)` encrypts both secret keys with AES-GCM and writes the JSON envelope.
- `load_keys(pin)` reads that envelope and decrypts it. A wrong PIN or changed file fails authentication.
- `create_keys(pin)` creates the permanent Ed25519 identity and random local history key, then saves them.
- `create_ephemeral_key()` creates a new X25519 key pair for a single chat.
- `create_transcript(...)` encodes the same initiator-first handshake facts for both peers to sign.
- `sign_transcript(private_key, transcript)` signs those bytes with Ed25519.
- `verify_transcript(public_bytes, transcript, signature)` checks the peer signature.
- `derive_directional_keys(...)` runs X25519 and HKDF, then splits the result into two AES keys, one per direction.
- `encrypt_message(...)` makes a fresh nonce and encrypts with AES-GCM. IDs and session ID are authenticated as AAD.
- `decrypt_message(...)` checks AAD and decrypts. Tampering raises an error.
- `encrypt_history(...)` encrypts the readable message with the local storage key before it reaches MySQL.
- `decrypt_history(...)` decrypts a saved history row when loading it.

### `history_db.py`

- `open_database()` reads the `LAN_CHAT_DB_*` environment values, creates the selected database if needed, and opens it.
- `initialize_tables(connection)` creates `contacts` and `messages` if missing.
- `pin_contact(connection, peer_id, identity_pub, display_name)` adds a first-seen peer or rejects a changed public key. It returns whether the key is trusted and the label to show.
- `set_nickname(connection, peer_id, nickname)` saves a local label override.
- `save_message(...)` creates a row ID, encrypts the text using the local storage key, and saves nonce and ciphertext.
- `load_messages(...)` reads rows for one peer and decrypts each message for display.

### `tui_inputs.py`, the temporary UI

- `start(shutdown_function)` creates the Tk window, wires the close button, starts queue polling with `root.after()`, and runs Tk's event loop.
- `process_incoming()` reads `state.incoming` and calls `router.route()`. It also turns the `None` disconnect marker into a `connection_lost` event.
- `close_window()` destroys the root window. Called by shutdown.
- `on_enter(event)` handles Enter in the entry field. It recognizes the `end()` shortcut, sends a pending input action, or sends chat text.
- `handle_input_action(text)` translates a prompt action name into the matching handler call.
- `set_enabled(enabled)` requests that the entry widget be enabled or disabled.
- `apply_entry_state()` applies that saved state to the widget.
- `request_input(callback, prompt)` stores a callback and enables the input. Used for retrying a bad peer selection.
- `process_ui_events()` reads `state.ui_events` and displays prompts, users, messages, history, and errors.
- `ShowUsersList(userlist)` prints available users and sets the selection action.
- `handle_username_selection(username)` checks the selection against the cached users and should call `handlers.initiate_chat()`.
- `ShowError(message)` prints an error.
- `start_chat(chat_partner)` enables chat input and sets the callback for sending messages.
- `DisplayChat(message)` prints a chat line.
- `send_chat_text(message)` calls `handlers.send_chat_message()`.

The current adapter is not the planned polished GUI. In the current source, the call to `handlers.initiate_chat(selected_user_id)` appears indented after the invalid-selection `return`, so a valid selection may not start a chat. This should be fixed when replacing or repairing this adapter.

## Chapter 7: Server call points, function by function

### `servermain.py`

- `start_server()` binds to all network interfaces on port 6969, accepts each connection, and starts a daemon thread calling `handle_client.handle_client(socket)`.

### `handle_client.py`

- `_cleanup_client(client)` finds and removes the disconnected user under the state lock, clears pending requests, returns a chat partner to idle, then sends notifications after unlocking. Called when the socket closes or errors.
- `handle_client(client)` runs in one thread per client. It buffers received bytes, uses `JSONDecoder.raw_decode()` to extract complete JSON messages, and calls `router.route()` for each. It calls `_cleanup_client()` on disconnect.

### Server `router.py`

- `route(client, msg_type, payload)` finds the registered user by socket. Before registration it only accepts `register`. While idle it handles chat requests and their replies. While chatting it forwards encrypted `chat` and `key_exchange` messages or handles `chat_end`.

### Server `handlers.py`

- `handle_register(client, message)` checks required fields, decodes the public key, recalculates its SHA-256 ID, adds a valid identity under the lock, replies, and broadcasts the user list.
- `handle_chat(from_user, to_user, payload)` checks that both users are still paired, copies the target socket under the lock, then relays the payload after unlocking. It also preserves the `key_exchange` message type when the router wraps it.
- `handle_chat_end(from_user)` changes both users to idle under the lock, then notifies them and broadcasts.
- `broadcast_user_list()` copies idle users' IDs, keys, labels, and sockets under the lock, then sends after unlocking.
- `handle_chatrequest(from_user, payload)` checks whether the target is free, records a pending request under the lock, and forwards the request.
- `handle_chatrequest_result(responder, payload)` checks the pending request; on accept it connects both users in server state and sends `chat_started`; on decline it notifies the requester. Failed start sends roll back the pairing.

### Server `utilities.py`

- `get_socket_from_user(target)` accepts either a fingerprint or socket. For a fingerprint it reads the user table under the lock.
- `send(target, msg_type, payload)` serializes JSON and uses a per-socket lock plus `sendall()` so concurrent sends do not mix bytes. It returns success or failure.
- `send_error(target, error_code, details)` packages an error message and calls `send()`.
- `get_user_by_socket(client)` searches the user table under the lock and returns a copied record.

## Chapter 8: The chat scene from request to first message

1. The initiator selects a peer fingerprint. `handlers.initiate_chat()` sets `chat_role` and sends `chatrequest`.
2. The server records that the target has a pending request and forwards `chatrequest` to that peer.
3. The receiving client shows a request prompt. If accepted, it calls `respond_to_chat_request()` and sends `chatrequest_result`.
4. The server changes both server-side users to `CHATTING` and sends `chat_started` to both clients.
5. The initiator makes a fresh X25519 key and random session nonce and sends a `key_exchange` offer.
6. The responder makes a fresh X25519 key. Both peers build the same transcript in initiator/responder order. The responder signs it and returns its public ephemeral key and signature.
7. The initiator verifies the responder's signature using the pinned Ed25519 key, derives two directional AES keys, signs the transcript, and sends a finish message.
8. The responder verifies the initiator's signature and derives the same two directional keys.
9. Each client loads its saved history and tells the UI that the secure chat is ready.
10. Each live message is encrypted with the direction's AES-GCM key, a fresh nonce, and sender/recipient/session data as authenticated information. The server forwards it without decrypting it.

## Chapter 9: Communication protocol

Every network message is JSON shaped like:

```json
{"type": "message_name", "payload": {"some": "values"}}
```

The TCP connection is a stream, not a sequence of ready-made messages. The server and client buffer data and use a JSON decoder to find complete objects. The server does not add a newline delimiter.

| Type | Sender → receiver | Main payload fields | Purpose |
| --- | --- | --- | --- |
| `register` | client → server | `user_id`, `identity_pub`, `display_name` | Register a public identity and label. |
| `register_result` | server → client | `message`, `user_id` | Registration result. |
| `user_list` | server → client | `users`: objects with `user_id`, `identity_pub`, `display_name` | Peer discovery. |
| `chatrequest` | client → server → peer | `target` or `from` | Ask to chat. |
| `chatrequest_result` | client → server → requester | `message`, `to`, optional reason | Accept or decline. |
| `chat_started` | server → both clients | `with` | Confirms pairing and begins handshake. |
| `key_exchange` | client → server → peer | `step` plus handshake data | Relays `offer`, `response`, and `finish`. |
| `chat` | client → server → peer | sender/recipient/session IDs, nonce, ciphertext | Relays encrypted text. |
| `chat_end` | client → server | optional message | Ask server to end pairing. |
| `chat_ended` | server → clients | message | Tells clients pairing ended. |
| `error` | server → client | `error`, optional `details` | Reports a rejected request. |

## Chapter 10: Encryption in everyday words

- The **Ed25519 identity key** is like a permanent signature stamp. Its public-key fingerprint is the account ID. Its private part never goes to the server.
- **TOFU** means “trust on first use.” The client saves the first public key it sees for a fingerprint. Later, a different key for the same fingerprint is rejected. TOFU does not prove the first key was genuine if an attacker replaces it on first contact.
- The **X25519 ephemeral key** is a temporary secret used only for one chat session. The handshake signs the shared transcript so a relay cannot quietly replace the temporary keys.
- **HKDF** turns the shared X25519 secret into two separate AES keys: one for initiator-to-responder, one for the reverse direction.
- **AES-GCM** encrypts the message and detects changes. The nonce is fresh for each message. The IDs and session ID are authenticated, so changing those values also causes decryption to fail.
- **The local storage key** is separate from chat keys. The recipient decrypts a live message in memory, then encrypts it again before saving it to local MySQL.
- **The PIN** is used with PBKDF2 to derive the key that encrypts the JSON key file. The file contains the Ed25519 private key and local storage key.

## Chapter 11: MySQL tables

Each client connects to its own local MySQL service and uses a database name from `LAN_CHAT_DB_NAME` (default `lan_chat`). The server does not use MySQL for active users; its user list is memory-only.

### `contacts`

- `peer_id`: fingerprint primary key.
- `identity_pub`: pinned 32-byte Ed25519 public key.
- `nickname`: optional label chosen locally.
- `display_name`: latest public label received from the server.

### `messages`

- `message_id`: row number used while encrypting the stored message.
- `peer_id`: fingerprint for the conversation; indexed for history lookup.
- `sender_id` and `recipient_id`: fingerprints describing direction.
- `created_at`: database timestamp.
- `nonce` and `ciphertext`: encrypted-at-rest message data.

## Chapter 12: UI boundary

The future GUI should call client handlers and consume `state.ui_events`. It should not send raw socket messages or modify crypto/session state directly.

Useful UI actions are `handle_server_ip`, `handle_server_port`, `load_or_create_keys`, `register_display_name`, `initiate_chat`, `respond_to_chat_request`, `send_chat_message`, `end_chat`, `set_peer_nickname`, and `load_peer_history`.

Useful UI events are `input_prompt`, `registration_result`, `user_list`, `user_list_refresh`, `chat_started`, `history_loaded`, `chat_message`, `chat_message_local`, `chat_ended`, `error`, and `connection_lost`. Each event is a dictionary with `type` and `payload`.

Tkinter widget updates must happen on Tk's main thread. A GUI can poll both queues with `root.after()`. The eventual Sun Valley theme belongs in the UI module; it should not change the client/server protocol.

## Chapter 13: Important limits in the current code

- `Client/src/tui_inputs.py` is still the simple old adapter, not the planned full Sun Valley interface.
- The user-selection handler currently has the `handlers.initiate_chat(selected_user_id)` call indented after a `return`, so the visible adapter may not start a chat from a valid selection. The two-client test drove the client handlers directly, so it did not test this UI control.
- `Client/src/e2ee.py` still contains pass-through `encrypt()` and `decrypt()` placeholders. The live handlers use `crypto_store.py`; the old file is not encryption.
- The server only remembers connected users in memory. Restarting it clears the active user list.
- TOFU cannot detect an impostor who substitutes a key on the very first contact.
- Database credentials must exist in the process environment. A password set in one terminal is not automatically available to a client launched separately from an IDE.
- The cryptographic helpers and server relay have been exercised in isolation, and a two-process client-core conversation with a temporary MySQL database passed. The graphical input path was not part of that test.

## Chapter 14: Suggested reading order

To learn the program without reading every file at once:

1. Read Chapter 1 and trace the diagram.
2. Follow first-time setup in Chapter 3 while reading `clientmain.py`, `handlers.py`, and `router.py`.
3. Read the queues and state chapter before opening `tui_inputs.py`.
4. Follow a chat request in Chapter 8, then read `Server/src/router.py` and `Server/src/handlers.py`.
5. Read the crypto chapter while looking at `crypto_store.py`.
6. Read the database chapter while looking at `history_db.py`.

If a function call feels unclear, search for the function name in the repository. Usually its definition describes the job, and the matching call shows which scene starts it.
