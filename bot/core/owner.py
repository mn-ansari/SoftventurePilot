import hashlib
import hmac
import secrets
import sqlite3

from bot.core.db import save_setting, setting


def set_password(db: sqlite3.Connection, password: str) -> None:
    if len(password) < 12:
        raise ValueError("Use at least 12 characters for the local owner password.")
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    save_setting(db, "owner", [salt, digest.hex()])
    db.execute("DELETE FROM sessions")


def verify(db: sqlite3.Connection, password: str) -> bool:
    stored = setting(db, "owner")
    if not isinstance(stored, list):
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(stored[0]), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), stored[1])


def session_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
