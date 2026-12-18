import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


def key_file_path():
    custom_path = os.environ.get("LAN_CHAT_KEY_FILE")
    if custom_path:
        return Path(custom_path)
    return Path.home() / ".lan_chat" / "keys.json"


def keys_exist():
    return key_file_path().exists()


def public_key_bytes(identity_private_key):
    identity_public_key = identity_private_key.public_key()
    return identity_public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw
    )


def fingerprint_from_public_bytes(public_bytes):
    # use the public key hash as the stable account id
    return hashlib.sha256(public_bytes).hexdigest()


def encode_bytes(value):
    return base64.b64encode(value).decode("ascii")


def decode_bytes(value):
    return base64.b64decode(value.encode("ascii"))


def derive_pin_key(pin, salt):
    # make a key from the pin before encrypting the key file
    pin_bytes = pin.encode("utf-8")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=600000
    )
    return kdf.derive(pin_bytes)


def save_keys(pin, identity_private_key, storage_key):
    # keep both private keys together in one encrypted file
    path = key_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    private_bytes = identity_private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption()
    )
    key_data = {"identity_private": encode_bytes(private_bytes), "storage_key": encode_bytes(storage_key)}
    plaintext = json.dumps(key_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    salt = os.urandom(16)
    nonce = os.urandom(12)
    # fresh random values prevent repeated encryption inputs
    pin_key = derive_pin_key(pin, salt)
    ciphertext = AESGCM(pin_key).encrypt(nonce, plaintext, b"lan-chat-keys-v1")

    envelope = {
        "version": 1,
        "salt": encode_bytes(salt),
        "nonce": encode_bytes(nonce),
        "ciphertext": encode_bytes(ciphertext)
    }
    path.write_text(json.dumps(envelope), encoding="utf-8")


def load_keys(pin):
    # a wrong pin fails the authenticated decryption
    path = key_file_path()
    envelope = json.loads(path.read_text(encoding="utf-8"))
    salt = decode_bytes(envelope["salt"])
    nonce = decode_bytes(envelope["nonce"])
    ciphertext = decode_bytes(envelope["ciphertext"])
    pin_key = derive_pin_key(pin, salt)
    plaintext = AESGCM(pin_key).decrypt(nonce, ciphertext, b"lan-chat-keys-v1")
    key_data = json.loads(plaintext.decode("utf-8"))
    private_bytes = decode_bytes(key_data["identity_private"])
    storage_key = decode_bytes(key_data["storage_key"])
    identity_private_key = ed25519.Ed25519PrivateKey.from_private_bytes(private_bytes)
    return identity_private_key, storage_key


def create_keys(pin):
    identity_private_key = ed25519.Ed25519PrivateKey.generate()
    storage_key = os.urandom(32)
    save_keys(pin, identity_private_key, storage_key)
    return identity_private_key, storage_key


def create_ephemeral_key():
    # make a new short lived key for each chat
    ephemeral_private_key = x25519.X25519PrivateKey.generate()
    ephemeral_public_key = ephemeral_private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw
    )
    return ephemeral_private_key, ephemeral_public_key


def create_transcript(initiator_id, responder_id, initiator_ephemeral, responder_ephemeral, session_nonce):
    # fixed field names and sorting give both peers the same signed bytes
    transcript_data = {
        "version": 1,
        "initiator_id": initiator_id,
        "responder_id": responder_id,
        "initiator_ephemeral": encode_bytes(initiator_ephemeral),
        "responder_ephemeral": encode_bytes(responder_ephemeral),
        "session_nonce": encode_bytes(session_nonce)
    }
    return json.dumps(transcript_data, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_transcript(identity_private_key, transcript):
    return identity_private_key.sign(transcript)


def verify_transcript(identity_public_bytes, transcript, signature):
    identity_public_key = ed25519.Ed25519PublicKey.from_public_bytes(identity_public_bytes)
    identity_public_key.verify(signature, transcript)


def derive_directional_keys(ephemeral_private_key, peer_ephemeral_bytes, session_nonce, transcript):
    # derive two keys so each direction has its own nonce space
    peer_ephemeral_key = x25519.X25519PublicKey.from_public_bytes(peer_ephemeral_bytes)
    shared_secret = ephemeral_private_key.exchange(peer_ephemeral_key)
    derived_bytes = HKDF(
        algorithm=hashes.SHA256(),
        length=64,
        salt=session_nonce,
        info=transcript
    ).derive(shared_secret)
    initiator_to_responder = derived_bytes[:32]
    responder_to_initiator = derived_bytes[32:]
    return initiator_to_responder, responder_to_initiator


def encrypt_message(key, message, sender_id, recipient_id, session_id):
    # authenticate message routing details along with the message text
    nonce = os.urandom(12)
    aad_data = {"sender_id": sender_id, "recipient_id": recipient_id, "session_id": session_id}
    aad = json.dumps(aad_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, message.encode("utf-8"), aad)
    return nonce, ciphertext


def decrypt_message(key, nonce, ciphertext, sender_id, recipient_id, session_id):
    aad_data = {"sender_id": sender_id, "recipient_id": recipient_id, "session_id": session_id}
    aad = json.dumps(aad_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
    return plaintext.decode("utf-8")


def encrypt_history(storage_key, peer_id, sender_id, recipient_id, message_id, message):
    # encrypt readable chat text again before saving it locally
    session_id = str(message_id)
    nonce, ciphertext = encrypt_message(storage_key, message, sender_id, recipient_id, session_id)
    return nonce, ciphertext


def decrypt_history(storage_key, peer_id, sender_id, recipient_id, message_id, nonce, ciphertext):
    session_id = str(message_id)
    return decrypt_message(storage_key, nonce, ciphertext, sender_id, recipient_id, session_id)
