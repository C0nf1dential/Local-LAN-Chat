import os

import mysql.connector

import crypto_store


def open_database():
    # read local mysql settings from the environment
    db_host = os.environ.get("LAN_CHAT_DB_HOST", "localhost")
    db_port = int(os.environ.get("LAN_CHAT_DB_PORT", "3306"))
    db_user = os.environ.get("LAN_CHAT_DB_USER", "root")
    db_password = os.environ.get("LAN_CHAT_DB_PASSWORD", "")
    db_name = os.environ.get("LAN_CHAT_DB_NAME", "lan_chat")
    for character in db_name:
        if not character.isalnum() and character != "_":
            raise ValueError("Database name may contain only letters, numbers, and underscores")
    connection = mysql.connector.connect(
        host=db_host,
        port=db_port,
        user=db_user,
        password=db_password
    )
    cursor = connection.cursor()
    cursor.execute("CREATE DATABASE IF NOT EXISTS " + db_name)
    cursor.close()
    connection.close()
    return mysql.connector.connect(
        host=db_host,
        port=db_port,
        user=db_user,
        password=db_password,
        database=db_name
    )


def initialize_tables(connection):
    # create the contact and encrypted message tables if needed
    cursor = connection.cursor()
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS contacts ("
        "peer_id CHAR(64) PRIMARY KEY, "
        "identity_pub BINARY(32) NOT NULL, "
        "nickname VARCHAR(100) NULL, "
        "display_name VARCHAR(100) NOT NULL)"
    )
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS messages ("
        "message_id BIGINT AUTO_INCREMENT PRIMARY KEY, "
        "peer_id CHAR(64) NOT NULL, "
        "sender_id CHAR(64) NOT NULL, "
        "recipient_id CHAR(64) NOT NULL, "
        "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
        "nonce BINARY(12) NOT NULL, "
        "ciphertext BLOB NOT NULL, "
        "INDEX messages_peer_id (peer_id))"
    )
    connection.commit()
    cursor.close()


def pin_contact(connection, peer_id, identity_pub, display_name):
    # reject a changed key for an identity already seen
    cursor = connection.cursor()
    cursor.execute("SELECT identity_pub, nickname FROM contacts WHERE peer_id = %s", (peer_id,))
    row = cursor.fetchone()
    if row is None:
        cursor.execute(
            "INSERT INTO contacts (peer_id, identity_pub, display_name) VALUES (%s, %s, %s)",
            (peer_id, identity_pub, display_name)
        )
        connection.commit()
        cursor.close()
        return True, display_name
    if bytes(row[0]) != identity_pub:
        cursor.close()
        return False, None
    nickname = row[1]
    if nickname:
        display_label = nickname
    else:
        display_label = display_name
    cursor.execute("UPDATE contacts SET display_name = %s WHERE peer_id = %s", (display_name, peer_id))
    connection.commit()
    cursor.close()
    return True, display_label


def set_nickname(connection, peer_id, nickname):
    cursor = connection.cursor()
    cursor.execute("UPDATE contacts SET nickname = %s WHERE peer_id = %s", (nickname, peer_id))
    connection.commit()
    cursor.close()


def save_message(connection, storage_key, peer_id, sender_id, recipient_id, message):
    # reserve a row id so it can be included in the storage encryption data
    cursor = connection.cursor()
    cursor.execute(
        "INSERT INTO messages (peer_id, sender_id, recipient_id, nonce, ciphertext) "
        "VALUES (%s, %s, %s, %s, %s)",
        (peer_id, sender_id, recipient_id, bytes(12), b"")
    )
    message_id = cursor.lastrowid
    nonce, ciphertext = crypto_store.encrypt_history(
        storage_key, peer_id, sender_id, recipient_id, message_id, message
    )
    cursor.execute(
        "UPDATE messages SET nonce = %s, ciphertext = %s WHERE message_id = %s",
        (nonce, ciphertext, message_id)
    )
    connection.commit()
    cursor.close()


def load_messages(connection, storage_key, peer_id):
    # decrypt only this peer's saved conversation
    cursor = connection.cursor()
    cursor.execute(
        "SELECT message_id, sender_id, recipient_id, nonce, ciphertext, created_at "
        "FROM messages WHERE peer_id = %s ORDER BY message_id",
        (peer_id,)
    )
    rows = cursor.fetchall()
    cursor.close()
    messages = []
    for row in rows:
        plaintext = crypto_store.decrypt_history(
            storage_key, peer_id, row[1], row[2], row[0], bytes(row[3]), bytes(row[4])
        )
        message = {
            "sender_id": row[1],
            "recipient_id": row[2],
            "message": plaintext,
            "created_at": row[5]
        }
        messages.append(message)
    return messages
