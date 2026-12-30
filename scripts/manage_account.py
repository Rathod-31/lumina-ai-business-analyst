"""Provision named accounts in the local system database. No HTTP role mutation."""
from argparse import ArgumentParser
from getpass import getpass

from api.access import ROLES, provision


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "assign"])
    parser.add_argument("username")
    parser.add_argument("role", choices=ROLES)
    args = parser.parse_args()
    password = None
    if args.action == "create":
        password = getpass("New password: ")
        if password != getpass("Confirm password: "):
            parser.error("Passwords differ")
    try:
        provision(args.username, args.role, password)
    except ValueError as error:
        parser.error(str(error))
    print("Account role saved.")


if __name__ == "__main__":
    main()
