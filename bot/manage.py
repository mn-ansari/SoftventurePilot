import argparse
from getpass import getpass
from pathlib import Path

from bot.core.backup import backup, restore
from bot.core.db import base_dir, connect, data_dir, migrate
from bot.core.owner import set_password


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["migrate", "owner", "backup", "restore"])
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--into", type=Path)
    parser.add_argument(
        "--connected", action="store_true", help="Back up the connected desk on port 8002"
    )
    args = parser.parse_args()
    action = args.action
    if args.connected and action != "backup":
        parser.error("--connected applies to backup only.")
    if action in {"backup", "restore"}:
        if not args.archive or (action == "restore" and not args.into):
            parser.error("Supply an archive path and, for restore, --into NEW_DIRECTORY.")
        password = getpass("Backup passphrase (12+ characters): ")
        try:
            if action == "backup":
                if password != getpass("Confirm passphrase: "):
                    parser.exit(1, "Passphrases differ.\n")
                backup(
                    base_dir() / "connected-live" if args.connected else data_dir(),
                    args.archive,
                    password,
                )
            else:
                restore(args.archive, args.into, password)
        except (OSError, ValueError, RuntimeError) as exc:
            parser.exit(1, f"Operation stopped. {exc}\n")
        print(
            "Encrypted backup saved."
            if action == "backup"
            else "Restored paused. Set a new owner password and reconcile history."
        )
        return
    root = data_dir()
    migrate(root)
    if action == "owner":
        password = getpass("Local owner password (12+ characters): ")
        if password != getpass("Confirm password: "):
            parser.exit(1, "Passwords differ.\n")
        with connect(root, write=True) as db:
            set_password(db, password)
    print("Local storage ready.")


if __name__ == "__main__":
    main()
