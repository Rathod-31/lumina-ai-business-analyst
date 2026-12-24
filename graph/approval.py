"""One-time, account- and request-bound confirmation for analysis turns."""
import hashlib
import json
import secrets
import time
from database import system_db


class InvalidApproval(ValueError):
    pass


def challenge(owner, session, question, token=None, approve=None):
    binding = hashlib.sha256(json.dumps([owner, session, question]).encode()).hexdigest()
    now = time.time()
    with system_db._get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS pending_turns (
            binding TEXT PRIMARY KEY, token TEXT NOT NULL, expires REAL NOT NULL)""")
        conn.execute("DELETE FROM pending_turns WHERE expires <= ?", (now,))
        if token is None and approve is None:
            nonce = secrets.token_urlsafe(32)
            conn.execute("INSERT OR REPLACE INTO pending_turns VALUES (?, ?, ?)",
                         (binding, hashlib.sha256(nonce.encode()).hexdigest(), now + 300))
            return nonce
        if not token or type(approve) is not bool:
            raise InvalidApproval
        key = hashlib.sha256(token.encode()).hexdigest()
        removed = conn.execute("DELETE FROM pending_turns WHERE binding=? AND token=? AND expires>?",
                               (binding, key, now)).rowcount
        if removed != 1:
            raise InvalidApproval
        return approve
