import sqlite3
import os
import sys

# Resolve project root so CONFIG can be imported regardless of CWD
_here = os.path.dirname(os.path.abspath(__file__))
_root = os.path.join(_here, "..")
if _root not in sys.path:
    sys.path.insert(0, _root)

import CONFIG
from datetime import datetime

_DB_PATH = CONFIG.DB_PATH


def _init():
    os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            link           TEXT PRIMARY KEY,
            title          TEXT,
            published_date TEXT,
            source         TEXT,
            body           TEXT,
            cached_at      TEXT
        )
    """)
    conn.commit()
    conn.close()


_init()


def get_cached(link: str) -> dict | None:
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM articles WHERE link = ?", (link,)).fetchone()
    conn.close()
    if row is None:
        return None
    return {k: row[k] for k in row.keys() if k != "cached_at"}


def upsert_cache(article: dict) -> None:
    conn = sqlite3.connect(_DB_PATH)
    conn.execute(
        """
        INSERT INTO articles (link, title, published_date, source, body, cached_at)
        VALUES (:link, :title, :published_date, :source, :body, :cached_at)
        ON CONFLICT(link) DO UPDATE SET
            title          = excluded.title,
            published_date = excluded.published_date,
            source         = excluded.source,
            body           = excluded.body,
            cached_at      = excluded.cached_at
        """,
        {**article, "cached_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
    )
    conn.commit()
    conn.close()
