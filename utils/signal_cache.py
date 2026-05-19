import json
import os
import sqlite3
import sys
from datetime import datetime

_here = os.path.dirname(os.path.abspath(__file__))
_root = os.path.join(_here, "..")
if _root not in sys.path:
    sys.path.insert(0, _root)

import CONFIG

_DB_PATH = CONFIG.DB_PATH


def _init():
    os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS signals (
            link        TEXT PRIMARY KEY,
            extracted   TEXT,
            enriched    TEXT,
            signal      TEXT,
            evaluation  TEXT,
            skipped     INTEGER DEFAULT 0,
            created_at  TEXT,
            updated_at  TEXT
        )
    """)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(signals)")}
    if "skipped" not in cols:
        conn.execute("ALTER TABLE signals ADD COLUMN skipped INTEGER DEFAULT 0")
    conn.commit()
    conn.close()


_init()


def get_signal(link: str) -> dict | None:
    """Return the full signal record for a link, or None on cache miss.

    Returned dict has keys: extracted, enriched, signal, evaluation, skipped.
    skipped=True means a previous run marked this entry as un-processable.
    """
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM signals WHERE link = ?", (link,)).fetchone()
    conn.close()
    if row is None:
        return None
    if row["skipped"]:
        return {"skipped": True, "extracted": None, "enriched": None, "signal": None, "evaluation": None}
    return {
        "skipped":    False,
        "extracted":  json.loads(row["extracted"]),
        "enriched":   json.loads(row["enriched"]),
        "signal":     json.loads(row["signal"]),
        "evaluation": json.loads(row["evaluation"]) if row["evaluation"] else None,
    }


def upsert_signal(link: str, record: dict) -> None:
    """Insert or replace a signal record keyed on article link."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(_DB_PATH)
    conn.execute(
        """
        INSERT INTO signals (link, extracted, enriched, signal, evaluation, skipped, created_at, updated_at)
        VALUES (:link, :extracted, :enriched, :signal, :evaluation, 0, :created_at, :updated_at)
        ON CONFLICT(link) DO UPDATE SET
            extracted  = excluded.extracted,
            enriched   = excluded.enriched,
            signal     = excluded.signal,
            evaluation = excluded.evaluation,
            skipped    = 0,
            updated_at = excluded.updated_at
        """,
        {
            "link":       link,
            "extracted":  json.dumps(record["extracted"],  ensure_ascii=False),
            "enriched":   json.dumps(record["enriched"],   ensure_ascii=False),
            "signal":     json.dumps(record["signal"],     ensure_ascii=False),
            "evaluation": json.dumps(record.get("evaluation"), ensure_ascii=False)
                          if record.get("evaluation") is not None else None,
            "created_at": now,
            "updated_at": now,
        },
    )
    conn.commit()
    conn.close()


def mark_skipped(link: str) -> None:
    """Mark an article link as permanently skipped (no ticker / un-processable)."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(_DB_PATH)
    conn.execute(
        """
        INSERT INTO signals (link, extracted, enriched, signal, evaluation, skipped, created_at, updated_at)
        VALUES (:link, NULL, NULL, NULL, NULL, 1, :now, :now)
        ON CONFLICT(link) DO UPDATE SET
            skipped    = 1,
            updated_at = excluded.updated_at
        """,
        {"link": link, "now": now},
    )
    conn.commit()
    conn.close()


def upsert_evaluation(link: str, evaluation: dict) -> None:
    """Update only the evaluation block for an existing signal record (Step 4, offline)."""
    conn = sqlite3.connect(_DB_PATH)
    conn.execute(
        "UPDATE signals SET evaluation = ?, updated_at = ? WHERE link = ?",
        (
            json.dumps(evaluation, ensure_ascii=False),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            link,
        ),
    )
    conn.commit()
    conn.close()
