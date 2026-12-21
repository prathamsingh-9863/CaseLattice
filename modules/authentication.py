"""Local account setup and PBKDF2 password verification."""
import hashlib
import hmac
import os
import sqlite3
import uuid
from datetime import datetime, timezone

from services.audit import record
from services.permissions import require

ITERATIONS = 600_000
MAX_ITERATIONS = 2_000_000
_DUMMY_SALT = os.urandom(16)
_DUMMY_HASH = hashlib.pbkdf2_hmac("sha256", b"caselattice-dummy-password", _DUMMY_SALT, ITERATIONS).hex()


def hash_password(password: str, salt: bytes | None = None) -> str:
    if len(password.strip()) < 12:
        raise ValueError("Use a password with at least 12 non-whitespace characters.")
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations_str, salt_hex, digest_hex = encoded.split("$")
        iterations = int(iterations_str)
        if algorithm != "pbkdf2_sha256" or not (100_000 <= iterations <= MAX_ITERATIONS):
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            iterations,
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


class AuthenticationService:
    def __init__(self, database):
        self.database = database

    def has_users(self) -> bool:
        with self.database.session() as connection:
            return connection.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

    def list_users(self, actor):
        require(actor["role"], "manage_users")
        with self.database.session() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT id,username,full_name,role,active,created_at FROM users ORDER BY username"
                )
            ]

    def set_active(self, actor, user_id, active):
        require(actor["role"], "manage_users")
        if user_id == actor["id"] and not active:
            raise ValueError("You cannot deactivate the account you are currently using.")
        with self.database.session() as connection:
            row = connection.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("User account not found.")
            connection.execute("UPDATE users SET active=? WHERE id=?", (int(bool(active)), user_id))
            record(connection, actor["id"], "User Access Changed", f"{'Activated' if active else 'Deactivated'} account {row['username']}", user_id)

    def create_first_admin(self, username: str, full_name: str, password: str) -> dict:
        username = username.strip()
        full_name = full_name.strip()
        if len(username) < 3 or not full_name:
            raise ValueError("Enter a name and a username with at least 3 characters.")
        encoded = hash_password(password)
        user_id = str(uuid.uuid4())
        with self.database.session() as connection:
            if connection.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise ValueError("Administrator setup has already been completed.")
            connection.execute(
                "INSERT INTO users(id,username,password_hash,role,full_name,created_at) VALUES(?,?,?,?,?,?)",
                (user_id, username, encoded, "ADMIN", full_name, datetime.now(timezone.utc).isoformat()),
            )
        return {"id": user_id, "username": username, "full_name": full_name, "role": "ADMIN", "active": 1}

    def create_user(self, actor: dict, username: str, full_name: str, password: str, role: str) -> str:
        require(actor["role"], "manage_users")
        username, full_name, role = username.strip(), full_name.strip(), role.upper()
        if len(username) < 3 or not full_name or role not in {"ADMIN", "INVESTIGATOR", "VIEWER"}:
            raise ValueError("Enter a name, a username with at least 3 characters, and a valid role.")
        user_id, encoded = str(uuid.uuid4()), hash_password(password)
        try:
            with self.database.session() as connection:
                connection.execute(
                    "INSERT INTO users(id,username,password_hash,role,full_name,created_at) VALUES(?,?,?,?,?,?)",
                    (user_id, username, encoded, role, full_name, datetime.now(timezone.utc).isoformat()),
                )
                record(connection, actor["id"], "User Created", f"Created {role} account {username}", user_id)
        except sqlite3.IntegrityError:
            raise ValueError("That username is already in use.") from None
        return user_id

    def login(self, username: str, password: str) -> dict | None:
        cleaned = username.strip()
        with self.database.session() as connection:
            row = connection.execute(
                "SELECT id,username,password_hash,role,full_name,active FROM users WHERE username=? COLLATE NOCASE",
                (cleaned,),
            ).fetchone()
        if row is None:
            verify_password(password, f"pbkdf2_sha256${ITERATIONS}${_DUMMY_SALT.hex()}${_DUMMY_HASH}")
            with self.database.session() as connection:
                record(connection, None, "Login Failed", f"Failed login attempt for unknown username {cleaned[:64]!r}")
            return None
        password_ok = verify_password(password, row["password_hash"])
        if not row["active"] or not password_ok:
            with self.database.session() as connection:
                record(connection, row["id"], "Login Failed", f"Failed login attempt for account {row['username']}", row["id"])
            return None
        with self.database.session() as connection:
            record(connection, row["id"], "User Login", f"User {row['username']} logged in", row["id"])
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "full_name": row["full_name"],
            "active": row["active"],
        }
