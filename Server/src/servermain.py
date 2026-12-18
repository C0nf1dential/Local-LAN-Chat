import socket
import threading
import handle_client

def start_server(port=6969, host="0.0.0.0"):
    global server
    HOST = host
    PORT = port
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((HOST, PORT))
    server.listen()
    print(f"server started on host: {socket.gethostbyname(socket.gethostname())}, port:{PORT}")
    while True:
        client, address = server.accept()
        t = threading.Thread(target=handle_client.handle_client, args=(client,))# starts a new thread per client
        t.daemon = True
        t.start()
        print(f"connected to {address}")

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=6969)
    parser.add_argument("--host", default="0.0.0.0")
    arguments = parser.parse_args()
    start_server(arguments.port, arguments.host)
