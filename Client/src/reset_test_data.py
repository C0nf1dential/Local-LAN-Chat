import os
from getpass import getpass
import sys

import history_db


def reset_key_file():
    # remove only this client's encrypted identity and storage keys
    key_path = os.path.join(os.path.expanduser("~"), ".lan_chat", "keys.json")
    if os.path.exists(key_path):
        os.remove(key_path)
        print("removed " + key_path)
    else:
        print("key file was already missing")


def reset_database():
    # keep the database but remove test contacts and encrypted messages
    password = os.environ.get("LAN_CHAT_DB_PASSWORD")
    if password is None:
        password = getpass("MySQL password: ")
    connection = history_db.open_database(password)
    cursor = connection.cursor()
    cursor.execute("TRUNCATE TABLE messages")
    cursor.execute("TRUNCATE TABLE contacts")
    connection.commit()
    cursor.close()
    connection.close()
    print("cleared contacts and messages")


def main():
    # require confirmation unless --yes is supplied for a test script
    confirmed = False
    if len(sys.argv) > 1 and sys.argv[1] == "--yes":
        confirmed = True
    else:
        answer = input("reset local test keys and chat history? type RESET: ")
        if answer == "RESET":
            confirmed = True

    if not confirmed:
        print("reset cancelled")
        return

    try:
        reset_database()
        reset_key_file()
        print("test reset complete")
    except Exception as error:
        print("test reset failed: " + str(error))


if __name__ == "__main__":
    main()
