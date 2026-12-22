"""Read only the local setup's gateway metadata, never payloads or tool output."""

import sqlite3
from contextlib import closing
from pathlib import Path
from .policy import NAME, PROJECT


def activity(name):
    if not NAME.fullmatch(name):
        raise ValueError("Invalid setup")
    base = PROJECT / ".local" / name
    db = base / "audit.sqlite"
    if not db.is_file():
        return {"calls": [], "configured": (base / "mcp.json").is_file()}
    if db.resolve() != db:
        raise ValueError("Unexpected journal path")
    with closing(
        sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)
    ) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT c.started, c.server, c.tool, c.source, c.admitted, i.phase
            FROM gateway_calls AS c JOIN intents AS i ON c.uid=i.id
            ORDER BY c.rowid DESC LIMIT 32"""
        )
        return {"calls": [dict(r) for r in rows], "configured": True}
