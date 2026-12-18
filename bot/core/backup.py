"""Portable authenticated snapshots. Restore never overwrites an installation."""

import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from bot.core.db import ROOT, connect, database_file, migrate, now, save_setting, setting, stamp
from bot.media.pipeline import digest

MAGIC = b"SVBK01"
BLOCK = 1024**2


def key(password: str, salt: bytes) -> bytes:
    if len(password) < 12:
        raise ValueError("Use at least 12 characters.")
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode())


def encrypt(source: Path, dest: Path, password: str) -> None:
    salt, nonce = os.urandom(16), os.urandom(12)
    cipher = Cipher(algorithms.AES(key(password, salt)), modes.GCM(nonce)).encryptor()
    with source.open("rb") as plain, dest.open("xb") as out:
        out.write(MAGIC + salt + nonce)
        while data := plain.read(BLOCK):
            out.write(cipher.update(data))
        out.write(cipher.finalize() + cipher.tag)


def decrypt(source: Path, dest: Path, password: str) -> None:
    with source.open("rb") as src, dest.open("xb") as out:
        if src.read(len(MAGIC)) != MAGIC or source.stat().st_size < len(MAGIC) + 44:
            raise ValueError("Invalid backup.")
        salt, nonce = src.read(16), src.read(12)
        offset = src.tell()
        remaining = src.seek(-16, os.SEEK_END) - offset
        cipher = Cipher(
            algorithms.AES(key(password, salt)), modes.GCM(nonce, src.read(16))
        ).decryptor()
        src.seek(offset)
        try:
            while remaining:
                block = src.read(min(BLOCK, remaining))
                if not block:
                    raise ValueError("Incomplete archive.")
                remaining -= len(block)
                out.write(cipher.update(block))
            out.write(cipher.finalize())
        except InvalidTag:
            raise ValueError("Wrong passphrase or damaged archive.") from None


def hashes(db: sqlite3.Connection) -> list[str]:
    result = []
    for sha, path in db.execute("SELECT DISTINCT sha256,private_path FROM assets"):
        if not re.fullmatch("[0-9a-f]{64}", sha) or path != sha:
            raise ValueError("Invalid asset reference.")
        result.append(sha)
    return result


def private(path: Path) -> None:
    if path.resolve().is_relative_to(ROOT / "apps" / "web"):
        raise ValueError("Choose private storage outside the dashboard.")


def backup(root: Path, archive: Path, password: str) -> None:
    private(archive)
    if not database_file(root).is_file():
        raise ValueError("Initialize local storage first.")
    with tempfile.TemporaryDirectory(dir=root) as temp:
        snapshot = Path(temp) / "database"
        bundle = Path(temp) / "bundle"
        with connect(root) as db, closing(sqlite3.connect(snapshot)) as copy:
            db.backup(copy)
            if (
                setting(copy, "paused") is not True
                or copy.execute(
                    "SELECT 1 FROM deliveries WHERE state IN ('uploading','submitting')"
                ).fetchone()
            ):
                raise ValueError("Pause and let active sends settle before backup.")
            files = hashes(copy)
            copy.execute("PRAGMA secure_delete=ON")
            copy.execute("DELETE FROM sessions")
            copy.execute(
                "DELETE FROM settings WHERE key IN ('owner','heartbeat','failed_logins','profile','verified',"
                "'connection','channel_review','buffer_limits')"
            )
            copy.execute("DELETE FROM uploads")
            copy.execute("UPDATE accounts SET secret_ref=NULL")
            copy.commit()
            copy.execute("VACUUM")
        with zipfile.ZipFile(bundle, "w", allowZip64=True) as z:
            z.write(snapshot, "database")
            for sha in files:
                media = root / "media" / sha
                if digest(media) != sha:
                    raise ValueError("A media hash changed.")
                z.write(media, sha)
        encrypt(bundle, archive, password)


def restore(archive: Path, destination: Path, password: str) -> None:
    private(destination)
    if destination.exists():
        raise ValueError("Restore requires a new directory.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        bundle = Path(temp) / "bundle"
        decrypt(archive, bundle, password)
        root = Path(temp) / "restore"
        (root / "media").mkdir(parents=True)
        with zipfile.ZipFile(bundle) as z:
            with z.open("database") as source, database_file(root).open("xb") as dbfile:
                shutil.copyfileobj(source, dbfile)
            migrate(root)
            with connect(root, write=True) as db:
                if (
                    db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                    or db.execute("PRAGMA foreign_key_check").fetchone()
                ):
                    raise ValueError("Database integrity check failed.")
                for sha in hashes(db):
                    path = root / "media" / sha
                    with z.open(sha) as src, path.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    if digest(path) != sha:
                        raise ValueError("Media integrity check failed.")
                save_setting(db, "paused", True)
                save_setting(db, "restore_review", True)
                # The original installation could have dispatched after this snapshot.
                db.execute(
                    "UPDATE deliveries SET state='uncertain',error_code='restore_check',updated_at=? "
                    "WHERE state IN ('queued','retry_wait','uploading','submitting')",
                    (stamp(now()),),
                )
                db.execute(
                    "UPDATE deliveries SET next_run_at=? WHERE state='submitted'", (stamp(now()),)
                )
        root.rename(destination)
