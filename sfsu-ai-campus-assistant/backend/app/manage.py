"""Create and manage accounts from the command line.

There is no public signup: the only way to get an account is for someone on the
team to make one here, on the machine that can reach the database.

    cd backend
    python -m app.manage create-user alice@sfsu.edu
    python -m app.manage set-password alice@sfsu.edu
    python -m app.manage list-users

Passwords are typed at a hidden prompt rather than passed as arguments, so they
never land in shell history or in the process list.
"""

import argparse
import getpass
import sys

from dotenv import load_dotenv
from pydantic import ValidationError

from app import auth


def _ask_password() -> str:
    first = getpass.getpass("Password (8-72 characters): ")
    if first != getpass.getpass("Repeat password: "):
        sys.exit("Passwords did not match. Nothing was changed.")
    return first


def _explain(exc: ValueError) -> str:
    # pydantic's own message is long; boil it down to the reasons.
    if isinstance(exc, ValidationError):
        return "; ".join(err["msg"] for err in exc.errors())
    return str(exc)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.manage", description=__doc__.split("\n")[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-user", help="create an account").add_argument("email")
    commands.add_parser("set-password", help="change an account's password").add_argument("email")
    commands.add_parser("list-users", help="list account emails")
    args = parser.parse_args()

    load_dotenv()
    if auth._use_mock():
        # Memory is per process, so an account made here would vanish the instant
        # this command exits. Refuse rather than silently do nothing useful.
        sys.exit(
            "USE_MOCK_AUTH=true keeps users in memory, so accounts created here would be "
            "lost immediately. Set USE_MOCK_AUTH=false and AUTH_DATABASE_URL in backend/.env."
        )

    auth.init_auth()
    try:
        if args.command == "list-users":
            for email in auth.list_accounts():
                print(email)
        elif args.command == "create-user":
            print(f"Created {auth.create_account(args.email, _ask_password())}")
        else:
            if not auth.change_password(args.email, _ask_password()):
                sys.exit(f"No account for {args.email}.")
            print(f"Password changed for {args.email}. They have been signed out everywhere.")
    except auth.EmailTaken:
        sys.exit(f"An account for {args.email} already exists. Use set-password to change it.")
    except ValueError as exc:
        sys.exit(f"Not saved: {_explain(exc)}")
    finally:
        auth.close_auth()


if __name__ == "__main__":
    main()
