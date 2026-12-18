import getpass
import multiprocessing
import os
from pathlib import Path
import queue
import socket
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]


def run_server(port):
    sys.path.insert(0, str(ROOT / "Server" / "src"))
    import servermain
    servermain.start_server(port)


def run_client(name, folder, port, password, commands, results):
    os.environ["LAN_CHAT_KEY_FILE"] = str(Path(folder) / "keys.json")
    os.environ["LAN_CHAT_DB_NAME"] = "lan_chat_test_" + name + "_" + Path(folder).parent.name
    sys.path.insert(0, str(ROOT / "Client" / "src"))
    import clientmain
    import crypto_store
    import handlers
    import router
    import state

    try:
        clientmain.connect("127.0.0.1", port)
        if not state.connection_ready.is_set():
            results.put((name, "failure", "connection failed"))
            return
        handlers.load_or_create_keys("test-pin", password)
        from cryptography.exceptions import InvalidTag
        try:
            crypto_store.load_keys("incorrect-test-pin")
        except InvalidTag:
            pass
        else:
            raise RuntimeError("incorrect PIN was accepted")
        while not state.shutdown_event.is_set():
            while not state.ui_events.empty():
                event = state.ui_events.get()
                if event["type"] == "keys_ready":
                    handlers.register_display_name(name)
                else:
                    results.put((name, event["type"], event["payload"]))
            try:
                message = state.incoming.get(timeout=0.05)
                if message is None:
                    break
                router.route(message["type"], message["payload"])
            except queue.Empty:
                pass
            try:
                command, value = commands.get_nowait()
            except queue.Empty:
                continue
            if command == "request":
                handlers.initiate_chat(value)
            elif command == "respond":
                handlers.respond_to_chat_request(value, "yes")
            elif command == "send":
                handlers.send_chat_message(value)
            elif command == "end":
                handlers.end_chat()
            elif command == "history":
                handlers.load_peer_history(value)
            elif command == "stop":
                break
    except Exception as error:
        results.put((name, "failure", str(error)))
    finally:
        if clientmain.server:
            clientmain.server.close()
        if state.database:
            state.database.close()


def main():
    password = os.environ.get("LAN_CHAT_DB_PASSWORD")
    if password is None:
        password = getpass.getpass("Local MySQL password: ")
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    processes = []
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    folder = tempfile.mkdtemp(prefix="lan_chat_")
    print("Test key files:", folder)
    server = context.Process(target=run_server, args=(port,))
    server.start()
    processes.append(server)
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    break
            except OSError:
                if time.monotonic() > deadline or not server.is_alive():
                    raise RuntimeError("server did not start")
                time.sleep(0.1)
        commands = {}
        for name in ("alice", "bob"):
            commands[name] = context.Queue()
            process = context.Process(target=run_client, args=(name, str(Path(folder) / name), port, password, commands[name], results))
            process.start()
            processes.append(process)

        saved = []

        def matches(data, field, expected):
            if field == "user_count":
                return len(data.get("users", [])) == expected
            if field == "history_message":
                for row in data.get("messages", []):
                    if row.get("message") == expected:
                        return True
                return False
            if field is None:
                return True
            return data.get(field) == expected

        def wait_for(name, event_type, field=None, expected=None):
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                for index, event in enumerate(saved):
                    if event[0] == name and event[1] == event_type and matches(event[2], field, expected):
                        return saved.pop(index)[2]
                try:
                    event = results.get(timeout=0.5)
                except queue.Empty:
                    continue
                if event[1] in ("failure", "setup_error", "database_error", "error"):
                    raise RuntimeError(str(event))
                saved.append(event)
            raise RuntimeError("timed out waiting for " + name + " " + event_type + "; pending events: " + str([(event[0], event[1]) for event in saved]) + "; process exit codes: " + str([process.exitcode for process in processes]))

        for name in ("alice", "bob"):
            wait_for(name, "registration_result", "message", "ok")
        alice_list = wait_for("alice", "user_list", "user_count", 1)
        bob_list = wait_for("bob", "user_list", "user_count", 1)
        bob_id = alice_list["users"][0]["user_id"]
        alice_id = bob_list["users"][0]["user_id"]
        commands["alice"].put(("request", bob_id))
        wait_for("bob", "chat_request", "from", alice_id)
        commands["bob"].put(("respond", alice_id))
        for name in ("alice", "bob"):
            wait_for(name, "chat_started")
        commands["alice"].put(("send", "hello bob"))
        wait_for("bob", "chat_message", "message", "hello bob")
        commands["bob"].put(("send", "hello alice"))
        wait_for("alice", "chat_message", "message", "hello alice")
        commands["alice"].put(("end", None))
        for name in ("alice", "bob"):
            wait_for(name, "chat_ended")
        commands["alice"].put(("history", bob_id))
        wait_for("alice", "history_loaded", "history_message", "hello bob")
        print("PASS: registration, discovery, handshake, messages, history, PIN rejection and chat end")
    finally:
        for process in processes[1:]:
            process.terminate()
            process.join()
        server.terminate()
        server.join()
        print("Test databases and key files are retained for inspection.")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
