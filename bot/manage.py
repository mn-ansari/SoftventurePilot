import argparse
from getpass import getpass

from bot.core.db import connect, data_dir, migrate
from bot.core.owner import set_password


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["migrate", "owner"])
    action = parser.parse_args().action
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
