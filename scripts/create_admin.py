#!/usr/bin/env python3
"""Create an administrator account, or promote an existing user to admin.

This is the only supported way to obtain the ``admin`` role: public registration always
creates ``analyst`` users. Run it on the server with database access.

The password is never taken from the command line (it would leak into shell history and the
process list). Provide it through the ``ABR_ADMIN_PASSWORD`` environment variable, or omit it
to be prompted without echo.

    python -m scripts.create_admin admin@example.com

If a user with that email already exists the script refuses, because anyone can
pre-register an address. Pass ``--promote`` only after verifying the account is the intended
administrator's; it then grants the admin role and resets the password to the one supplied.
Existing sessions are not revoked (tokens remain valid until they expire).
Run ``alembic upgrade head`` first; this script does not migrate the database.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from backend.app.services.auth import AuthService
from backend.core.errors import AppError
from backend.database.session import get_session_factory


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    result.add_argument("email", help="admin email address")
    result.add_argument(
        "--promote",
        action="store_true",
        help="promote an existing user to admin and reset their password",
    )
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    password = os.environ.get("ABR_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    try:
        with get_session_factory()() as session:
            service = AuthService(session)
            existed = service.get_by_email(args.email) is not None
            user = service.create_admin(args.email, password, promote_existing=args.promote)
            action = "promoted" if existed else "created"
            print(f"admin {action}: {user.email} (id {user.id})")
        return 0
    except AppError as exc:
        print(f"create_admin failed: {exc.message}", file=sys.stderr)
        return 2
    except Exception as exc:  # clear failure without a traceback or any secret
        print(f"create_admin failed: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
