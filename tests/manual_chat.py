import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]


def main():
    # use a separate port and storage for each manual run
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    folder = Path(tempfile.mkdtemp(prefix="lan_chat_manual_"))
    processes = []
    try:
        server = subprocess.Popen([
            sys.executable, str(ROOT / "Server" / "src" / "servermain.py"),
            "--host", "127.0.0.1", "--port", str(port)
        ])
        processes.append(server)
        deadline = time.monotonic() + 10
        while True:
            if server.poll() is not None:
                raise RuntimeError("Server stopped before startup.")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    break
            except OSError:
                if time.monotonic() > deadline:
                    raise RuntimeError("Server did not start.")
                time.sleep(0.1)

        for name in ("alice", "bob"):
            environment = os.environ.copy()
            environment["LAN_CHAT_KEY_FILE"] = str(folder / name / "keys.json")
            environment["LAN_CHAT_DB_NAME"] = folder.name + "_" + name
            client = subprocess.Popen([
                sys.executable, str(ROOT / "Client" / "src" / "clientmain.py")
            ], env=environment)
            processes.append(client)

        print("\nServer IP: 127.0.0.1")
        print("Server port:", port)
        print("Test storage:", folder)
        print("Use different display names, such as Alice and Bob.")
        print("Enter your local MySQL password in each window.")
        print("Follow tests/MANUAL_CHECKLIST.md for the checks.")
        input("\nClose both chat windows, then press Enter to stop the server: ")
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                process.wait()
        print("Manual test processes stopped. Test storage is retained.")


if __name__ == "__main__":
    main()
