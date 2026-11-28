"""CLI helper to provision a SolveX administrator account securely."""
import getpass
import re
import sqlite3
import sys
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

from server import DB_PATH, init_db

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_ADMIN_PASSWORD_LEN = 12


def main() -> int:
    init_db()
    print("=== SolveX Administrator Account Setup ===")
    name = input("Administrator full name [SolveX Admin]: ").strip() or "SolveX Admin"
    email = input("Administrator email: ").strip().lower()

    if not EMAIL_RE.match(email) or len(email) > 120:
        print("Error: Please enter a valid email address.", file=sys.stderr)
        return 1

    password = getpass.getpass(f"Password (minimum {MIN_ADMIN_PASSWORD_LEN} characters): ")
    if len(password) < MIN_ADMIN_PASSWORD_LEN or len(password) > 128:
        print(
            f"Error: Password must be between {MIN_ADMIN_PASSWORD_LEN} and 128 characters.",
            file=sys.stderr,
        )
        return 1

    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Error: Passwords do not match.", file=sys.stderr)
        return 1

    password_hash = generate_password_hash(password)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    try:
        with sqlite3.connect(DB_PATH, timeout=10) as conn:
            conn.execute(
                """
                INSERT INTO users (name, email, password_hash, role, created_at)
                VALUES (?, ?, ?, 'admin', ?)
                """,
                (name, email, password_hash, now_iso),
            )
    except sqlite3.IntegrityError:
        print("Error: An account with that email already exists.", file=sys.stderr)
        return 1

    print(f"Created administrator account for {email}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())