"""Password storage using per-account random salts and memory-hard scrypt.
The encoded digest is versioned for future parameter upgrades.
"""

import hashlib, hmac, secrets, threading

_N = 2**15
_R = 8
_P = 3
_LOCK = threading.BoundedSemaphore(4)


def derive(password, salt):
    with _LOCK:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=_N,
            r=_R,
            p=_P,
            dklen=32,
            maxmem=128 * 1024 * 1024,
        )


def hash_password(password):
    salt = secrets.token_bytes(16)
    return "scrypt-v1$" + salt.hex() + "$" + derive(password, salt).hex()


def verify_password(password, encoded):
    # Make unknown and passwordless accounts perform equivalent KDF work.
    if not encoded:
        derive(password, b"\x00" * 16)
        return False
    try:
        version, salt, digest = encoded.split("$")
        if version != "scrypt-v1":
            return False
        return hmac.compare_digest(
            derive(password, bytes.fromhex(salt)), bytes.fromhex(digest)
        )
    except (ValueError, TypeError):
        return False
