"""Server-managed account roles and privacy boundaries for Lumina."""
import re

from config.settings import settings
from database import system_db as db

ROLES = ("member", "analyst", "admin")


def restricted():
    return settings.APP_ENV in {"staging", "production"}


def valid_account(user, password):
    return (bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@+-]{2,95}", user))
            and user.casefold() not in {"guest", "admin"}
            and len(password.strip()) >= 12 and len(password.encode()) <= 72)


def role(user):
    if not user:
        return "member"
    # Read the current assignment on every check, without creating a missing store.
    with db._get_connection(read_only=True) as conn:
        row = conn.execute("SELECT role FROM account_roles WHERE username=?", (user,)).fetchone()
    if row:
        return row["role"] if row["role"] in ROLES else "member"
    return "member" if restricted() else "analyst"


def provision(user, account_role, password=None):
    """Operator-only helper. Creation and privilege assignment share a transaction."""
    from api.security import hash_password
    from datetime import datetime, timezone
    if account_role not in ROLES or user.casefold() in {"guest", "admin"}:
        raise ValueError("Choose a named account and supported role")
    if password is not None and not valid_account(user, password):
        raise ValueError("Use a valid username and a password of 12 or more characters, up to 72 bytes")
    db.init_system_db()
    with db._get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT 1 FROM users WHERE username=?", (user,)).fetchone()
        if password is not None:
            if existing:
                raise ValueError("Account already exists")
            conn.execute("INSERT INTO users(username,password_hash,created_at) VALUES (?,?,?)",
                         (user, hash_password(password), datetime.now(timezone.utc).isoformat()))
        elif not existing:
            raise ValueError("Unknown account")
        conn.execute("INSERT OR REPLACE INTO account_roles(username,role) VALUES (?,?)", (user, account_role))


def mask(text):
    """Best-effort masking for evaluation previews and agent prompts."""
    text = re.sub(r"(?i)\b(?:bearer\s+|(?:password|api[_ -]?key|token)\s*[:=]\s*)[^\s,;]+", "[secret]", text)
    text = re.sub(r"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}", "[email]", text)
    return re.sub(r"(?<!\w)\+?\d(?:[ ()-]*\d){9,18}(?!\w)", "[number]", text)
