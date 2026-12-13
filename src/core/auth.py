"""Authentication & roles (F11). Passwords: PBKDF2-HMAC-SHA256 + random 16-byte salt, never stored in clear."""
import hashlib
import hmac
import os
import re
from dataclasses import dataclass
from typing import Optional

from .app_logging import audit, log
from .database import Database

ITERATIONS = 200_000
ROLES = ("Admin", "Student", "Faculty")
_USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


class AuthError(ValueError):
    """User-facing validation / login error."""


@dataclass(frozen=True)
class User:
    username: str
    full_name: str
    id_number: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "Admin"


def _hash(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def create_user(db: Database, username: str, password: str, full_name: str, id_number: str, role: str) -> User:
    username, full_name, id_number = username.strip(), full_name.strip(), id_number.strip()
    if not _USERNAME.match(username):
        raise AuthError("Username must be 3-32 characters: letters, digits, '_', '.', '-'.")
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters.")
    if not full_name:
        raise AuthError("Full name is required.")
    if role not in ROLES:
        raise AuthError("Invalid role.")
    if role != "Admin" and not id_number:
        raise AuthError("ID number is required for students and faculty.")
    salt = os.urandom(16)
    try:
        with db.transaction() as c:
            c.execute("INSERT INTO users(username, full_name, id_number, role, salt, pw_hash, iterations) "
                      "VALUES (?,?,?,?,?,?,?)",
                      (username, full_name, id_number, role, salt, _hash(password, salt, ITERATIONS), ITERATIONS))
    except Exception as exc:                                  # sqlite3.IntegrityError => duplicate
        if "UNIQUE" in str(exc):
            raise AuthError(f"Username '{username}' is already taken.") from exc
        raise
    audit(username, "USER_CREATED", f"role={role}")
    return User(username, full_name, id_number, role)


def login(db: Database, username: str, password: str) -> User:
    """Constant-time hash comparison; identical error text for unknown user / wrong password."""
    row = db.conn.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()
    if row is None:
        _hash(password, b"\0" * 16, ITERATIONS)               # burn the same time -> no user enumeration
        log.warning("failed login for unknown user %r", username)
        raise AuthError("Invalid username or password.")
    if not hmac.compare_digest(_hash(password, row["salt"], row["iterations"]), row["pw_hash"]):
        log.warning("failed login for %r", username)
        raise AuthError("Invalid username or password.")
    audit(row["username"], "LOGIN", "")
    return User(row["username"], row["full_name"], row["id_number"], row["role"])


def change_password(db: Database, username: str, old: str, new: str) -> None:
    login(db, username, old)                                  # re-verify the old password
    if len(new) < 8:
        raise AuthError("New password must be at least 8 characters.")
    salt = os.urandom(16)
    with db.transaction() as c:
        c.execute("UPDATE users SET salt=?, pw_hash=?, iterations=? WHERE username=?",
                  (salt, _hash(new, salt, ITERATIONS), ITERATIONS, username))
    audit(username, "PASSWORD_CHANGED", "")


def ensure_default_admin(db: Database) -> Optional[str]:
    """First run: create admin/ChangeMe123 if no admin exists. Returns the password so UI can warn."""
    if db.conn.execute("SELECT 1 FROM users WHERE role='Admin' LIMIT 1").fetchone():
        return None
    create_user(db, "admin", "ChangeMe123", "System Administrator", "", "Admin")
    return "ChangeMe123"
