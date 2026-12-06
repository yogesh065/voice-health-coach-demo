"""10-day long-term memory in SQLite, keyed by a private profile code.

Only approved, structured records are stored (never chat text). Records older than 10 days are
removed when a profile loads. On Streamlit Community Cloud the disk is ephemeral, so memory is
lost when the app restarts; run locally or self-host for durable memory. Demo only: anyone who
knows the profile code can read that profile, so use dummy data.
"""
import datetime as dt
import hashlib
import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path

RETENTION_DAYS = 10


def _db_path() -> Path:
    for base in (os.environ.get("HEALTH_COACH_MEMORY_DIR"), "data", tempfile.gettempdir()):
        if not base:
            continue
        try:
            p = Path(base)
            p.mkdir(parents=True, exist_ok=True)
            probe = p / ".write_test"
            probe.write_text("ok")
            probe.unlink()
            return p / "memory.db"
        except OSError:
            continue
    raise OSError("no writable folder for memory")


def _conn():
    c = sqlite3.connect(_db_path(), timeout=10)
    c.execute(
        "CREATE TABLE IF NOT EXISTS records (id INTEGER PRIMARY KEY AUTOINCREMENT, profile TEXT NOT NULL, "
        "day TEXT NOT NULL, kind TEXT, body TEXT NOT NULL, created REAL NOT NULL)"
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_profile_day ON records(profile, day)")
    return c


def profile_id(code: str) -> str:
    return hashlib.sha256(("health-coach-demo:" + code.strip().lower()).encode()).hexdigest()[:24]


def cutoff_day() -> str:
    return (dt.date.today() - dt.timedelta(days=RETENTION_DAYS - 1)).isoformat()


def prune() -> int:
    with _conn() as c:
        cur = c.execute("DELETE FROM records WHERE day < ?", (cutoff_day(),))
        return cur.rowcount


def save(profile: str, rec: dict) -> None:
    day = str(rec.get("date") or dt.date.today().isoformat())
    with _conn() as c:
        c.execute(
            "INSERT INTO records (profile, day, kind, body, created) VALUES (?, ?, ?, ?, ?)",
            (profile, day, rec.get("type"), json.dumps(rec, sort_keys=True), time.time()),
        )


def load(profile: str) -> list:
    prune()
    with _conn() as c:
        rows = c.execute("SELECT body FROM records WHERE profile = ? ORDER BY day, id", (profile,)).fetchall()
    return [json.loads(r[0]) for r in rows]


def forget(profile: str) -> int:
    with _conn() as c:
        return c.execute("DELETE FROM records WHERE profile = ?", (profile,)).rowcount


def location() -> str:
    try:
        return str(_db_path())
    except OSError:
        return "unavailable"
