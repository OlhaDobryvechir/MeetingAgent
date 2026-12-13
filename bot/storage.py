"""SQLite storage: reply rules, AI connection profiles, key/value settings, comment log."""
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, os.environ.get("BOT_DB_PATH", "data/bot.db"))

_init_lock = threading.Lock()
_initialized = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS rules (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    position      INTEGER NOT NULL DEFAULT 0,
    include_words TEXT    NOT NULL DEFAULT '',
    include_mode  TEXT    NOT NULL DEFAULT 'any',   -- 'any' | 'all'
    exclude_words TEXT    NOT NULL DEFAULT '',
    response      TEXT    NOT NULL,
    enabled       INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_profiles (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name    TEXT NOT NULL,
    config  TEXT NOT NULL            -- JSON, see bot/ai.py
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS comment_log (
    comment_id   TEXT PRIMARY KEY,
    page_id      TEXT,
    post_id      TEXT,
    from_id      TEXT,
    from_name    TEXT,
    message      TEXT,
    source       TEXT,               -- 'rule' | 'ai' | 'none'
    rule_id      INTEGER,
    reply        TEXT,
    status       TEXT,               -- 'processing' | 'sent' | 'dry-run' | 'skipped' | 'error'
    detail       TEXT,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    global _initialized
    if not _initialized:
        with _init_lock:
            if not _initialized:
                os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
                c = sqlite3.connect(DB_PATH)
                c.executescript(SCHEMA)
                c.close()
                _initialized = True
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def db():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# ---------- settings ----------

def get_setting(key: str, default=None):
    with db() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value) -> None:
    with db() as c:
        if value is None:
            c.execute("DELETE FROM settings WHERE key=?", (key,))
        else:
            c.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )


# ---------- rules ----------

RULE_FIELDS = ("include_words", "include_mode", "exclude_words", "response", "enabled", "position")


def list_rules(enabled_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM rules"
    if enabled_only:
        sql += " WHERE enabled=1"
    sql += " ORDER BY position, id"
    with db() as c:
        return [dict(r) for r in c.execute(sql)]


def _clean_rule(data: dict) -> dict:
    out = {}
    for k in RULE_FIELDS:
        if k in data:
            out[k] = data[k]
    if "include_mode" in out and out["include_mode"] not in ("any", "all"):
        out["include_mode"] = "any"
    if "enabled" in out:
        out["enabled"] = 1 if out["enabled"] in (True, 1, "1", "true", "on") else 0
    if "position" in out:
        out["position"] = int(out["position"] or 0)
    for k in ("include_words", "exclude_words", "response"):
        if k in out:
            out[k] = str(out[k] or "").strip()
    return out


def create_rule(data: dict) -> dict:
    d = _clean_rule(data)
    if not d.get("response"):
        raise ValueError("response is required")
    with db() as c:
        if "position" not in d:
            d["position"] = (c.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM rules").fetchone()[0])
        d.setdefault("include_mode", "any")
        d.setdefault("enabled", 1)
        d["created_at"] = d["updated_at"] = now()
        cols = ",".join(d)
        cur = c.execute(f"INSERT INTO rules({cols}) VALUES({','.join('?' * len(d))})", tuple(d.values()))
        return dict(c.execute("SELECT * FROM rules WHERE id=?", (cur.lastrowid,)).fetchone())


def update_rule(rule_id: int, data: dict) -> dict | None:
    d = _clean_rule(data)
    if "response" in d and not d["response"]:
        raise ValueError("response is required")
    with db() as c:
        if d:
            d["updated_at"] = now()
            sets = ",".join(f"{k}=?" for k in d)
            c.execute(f"UPDATE rules SET {sets} WHERE id=?", (*d.values(), rule_id))
        row = c.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone()
        return dict(row) if row else None


def delete_rule(rule_id: int) -> bool:
    with db() as c:
        return c.execute("DELETE FROM rules WHERE id=?", (rule_id,)).rowcount > 0


def reorder_rules(ids: list[int]) -> None:
    with db() as c:
        for pos, rid in enumerate(ids, start=1):
            c.execute("UPDATE rules SET position=? WHERE id=?", (pos, int(rid)))


# ---------- AI profiles ----------

def list_profiles() -> list[dict]:
    with db() as c:
        rows = c.execute("SELECT * FROM ai_profiles ORDER BY id").fetchall()
    return [{"id": r["id"], "name": r["name"], "config": json.loads(r["config"])} for r in rows]


def get_profile(profile_id) -> dict | None:
    if profile_id in (None, ""):
        return None
    with db() as c:
        r = c.execute("SELECT * FROM ai_profiles WHERE id=?", (int(profile_id),)).fetchone()
    return {"id": r["id"], "name": r["name"], "config": json.loads(r["config"])} if r else None


def save_profile(profile_id, name: str, config: dict) -> dict:
    with db() as c:
        if profile_id:
            c.execute("UPDATE ai_profiles SET name=?, config=? WHERE id=?",
                      (name, json.dumps(config), int(profile_id)))
            pid = int(profile_id)
        else:
            pid = c.execute("INSERT INTO ai_profiles(name, config) VALUES(?, ?)",
                            (name, json.dumps(config))).lastrowid
    return get_profile(pid)


def delete_profile(profile_id: int) -> bool:
    with db() as c:
        return c.execute("DELETE FROM ai_profiles WHERE id=?", (int(profile_id),)).rowcount > 0


# ---------- comment log ----------

def claim_comment(comment_id: str, **fields) -> bool:
    """Insert the comment as 'processing'. Returns False if it was already seen (Meta retries)."""
    ts = now()
    with db() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO comment_log(comment_id, page_id, post_id, from_id, from_name, message, "
            "status, created_at, updated_at) VALUES(?,?,?,?,?,?, 'processing', ?, ?)",
            (comment_id, fields.get("page_id"), fields.get("post_id"), fields.get("from_id"),
             fields.get("from_name"), fields.get("message"), ts, ts),
        )
        return cur.rowcount > 0


def finish_comment(comment_id: str, **fields) -> None:
    allowed = {k: v for k, v in fields.items() if k in ("source", "rule_id", "reply", "status", "detail")}
    allowed["updated_at"] = now()
    sets = ",".join(f"{k}=?" for k in allowed)
    with db() as c:
        c.execute(f"UPDATE comment_log SET {sets} WHERE comment_id=?", (*allowed.values(), comment_id))


def recent_comments(limit: int = 50) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM comment_log ORDER BY created_at DESC LIMIT ?", (limit,))]
