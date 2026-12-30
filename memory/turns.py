"""Bounded context for one conversation and explicitly saved, account-owned answers."""
import json
import time
import uuid
from datetime import datetime, timezone

from database import system_db as db

ACTIVE = 1800
RETENTION = 30 * 86400
MAX_SAVED = 50
REGIONS = {"North", "South", "East", "West", "Central"}


def prepare():
    db.init_system_db()
    now = time.time()
    with db._get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS saved_answers (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, session_id TEXT NOT NULL,
            question TEXT NOT NULL, answer TEXT NOT NULL, metadata TEXT NOT NULL,
            created REAL NOT NULL, expires REAL NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS saved_owner ON saved_answers(owner, created)")
        conn.execute("DELETE FROM saved_answers WHERE expires <= ?", (now,))
        conn.execute("""CREATE TABLE IF NOT EXISTS conversation_versions (
            session_id TEXT PRIMARY KEY, revision TEXT NOT NULL, expires REAL NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS conversation_expiry ON conversation_versions(expires)")
        conn.execute("""DELETE FROM sessions WHERE session_id IN (
            SELECT session_id FROM conversation_versions WHERE expires <= ?)""", (now,))
        conn.execute("DELETE FROM conversation_versions WHERE expires <= ?", (now,))


def begin(key):
    """Scope approvals and writes to one version. Deletion invalidates outstanding work."""
    prepare()
    with db._get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO conversation_versions VALUES (?,?,?)",
                     (key, uuid.uuid4().hex, time.time() + RETENTION))
        return conn.execute("SELECT revision FROM conversation_versions WHERE session_id=?", (key,)).fetchone()[0]


def commit(key, revision, user, question, state):
    now = time.time()
    with db._get_connection() as conn:
        updated = conn.execute("""UPDATE conversation_versions SET revision=?, expires=?
            WHERE session_id=? AND revision=? AND expires>?""",
            (uuid.uuid4().hex, now + RETENTION, key, revision, now)).rowcount
        if not updated:
            return False
        conn.execute("""INSERT OR REPLACE INTO sessions
            (session_id,username,question,state_json,created_at) VALUES (?,?,?,?,?)""",
            (key, user, question, json.dumps(state), datetime.utcnow().isoformat()))
    return True


def save(user, req):
    prepare()
    item = uuid.uuid4().hex
    now = time.time()
    metadata = json.dumps(req.metadata or {}, allow_nan=False)
    if len(metadata) > 4096 or not req.question.strip() or not req.answer.strip():
        raise ValueError
    with db._get_connection() as conn:
        conn.execute("INSERT INTO saved_answers VALUES (?,?,?,?,?,?,?,?)", (
            item, user, req.session_id, req.question, req.answer, metadata, now, now + RETENTION))
        conn.execute("""DELETE FROM saved_answers WHERE id IN
            (SELECT id FROM saved_answers WHERE owner=? ORDER BY created DESC, rowid DESC LIMIT -1 OFFSET ?)""",
                     (user, MAX_SAVED))
    return item


def recall(user, query):
    prepare()
    with db._get_connection() as conn:
        rows = conn.execute("""SELECT * FROM saved_answers WHERE owner=?
            ORDER BY created DESC, rowid DESC""", (user,)).fetchall()
    needle = query.casefold()
    return [dict(id=r["id"], question=r["question"], answer=r["answer"], user=user,
                 session_id=r["session_id"], metadata=json.loads(r["metadata"]),
                 created_at=datetime.fromtimestamp(r["created"], timezone.utc).isoformat(),
                 expires_at=datetime.fromtimestamp(r["expires"], timezone.utc).isoformat())
            for r in rows if needle in r["question"].casefold() or needle in r["answer"].casefold()]


def remove(user, item):
    prepare()
    with db._get_connection() as conn:
        return conn.execute("DELETE FROM saved_answers WHERE owner=? AND id=?", (user, item)).rowcount


def forget(user, session, key):
    prepare()
    with db._get_connection() as conn:
        conn.execute("DELETE FROM conversation_versions WHERE session_id=?", (key,))
        conn.execute("DELETE FROM sessions WHERE username=? AND session_id=?", (user, key))
        conn.execute("DELETE FROM saved_answers WHERE owner=? AND session_id=?", (user, session))


def recent(saved, user):
    if not saved or saved["user"] != user:
        return None
    item = saved["state"].get("conversation", {})
    if 0 <= time.time() - item.get("context_time", 0) <= ACTIVE:
        return item
    return None


def summarize(state, previous):
    """Never use a saved answer, document passage or raw result table as a prompt."""
    route = state["route"]
    if state.get("verification") in {"blocked", "failed", "unavailable"}:
        return {}
    if route in {"general", "calculator"}:
        return previous or {}
    if route == "clarify" and not state.get("pending_group") and not state.get("pending_pdf"):
        return {}
    if route not in {"sql_only", "rag_only", "both", "clarify"}:
        return {}
    question = state["question"]
    if len(question) > 500 or any(t["step"] == "approval" for t in state["execution_trace"]):
        return {}
    item = dict(context_time=state["context_time"], route=route, question=question)
    if state.get("pending_pdf"):
        item["pending_pdf"] = state["pending_pdf"]
    if state.get("pending_group"):
        item["pending_group"] = state["pending_group"]
    citations = state.get("citations", [])
    # Two distinct references suffice to detect ambiguous file follow-ups.
    refs = list(dict.fromkeys((c.get("source"), c.get("doc_id")) for c in citations))[:2]
    item["citations"] = [dict(source=s, doc_id=i) for s, i in refs if s and i and len(s) <= 255]
    info = state.get("sales_metric") or {}
    rows = state.get("results", [])
    if route == "sql_only" and state.get("verification") == "evidence_checked":
        if info.get("metric") == "total_revenue" and info.get("dimensions") == ["region"]:
            if info.get("scope") == "all recorded dates" and rows:
                item["regional"] = True
                if len(rows) == 1 and rows[0]["region"] in REGIONS:
                    item["selected"] = rows[0]["region"]
        if question.startswith("Compare year-to-date revenue in ") and len(rows) == 2:
            item["compared"] = True
    label = " ".join([info.get("metric", route), *info.get("dimensions", [])]).replace("_", " ")
    item["summary"] = ((previous or {}).get("summary", []) + [label[:90]])[-5:]
    return item
