# tests/utils.py
import base64
import uuid

from nacl.signing import SigningKey


def is_keypair_valid(private_key_b64: str, public_key_b64: str) -> bool:
    try:
        priv = base64.b64decode(private_key_b64)
        pub = base64.b64decode(public_key_b64)
        sk = SigningKey(priv)
        return sk.verify_key.encode() == pub
    except Exception:
        return False


def is_valid_uuid4(uuid_as_string: str) -> bool:
    try:
        u = uuid.UUID(uuid_as_string)
        return u.version == 4
    except Exception:
        return False
