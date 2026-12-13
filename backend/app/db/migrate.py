"""Apply db/migrations/NNN_name.sql in order, each once, and record it in schema_migrations."""
import re
import time
from pathlib import Path

from .client import db

MIGRATIONS = Path(__file__).parent / "migrations"
_ADD_COLUMN = re.compile(r"ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(\w+)", re.I)


def _statements(sql: str) -> list:
    sql = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    return [s.strip() for s in sql.split(";") if s.strip()]


def _columns(con, table: str) -> set:
    return {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}


def init_db():
    con = db()
    con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at REAL NOT NULL)")
    done = {r["version"] for r in con.execute("SELECT version FROM schema_migrations")}
    for f in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
        if f.stem in done:
            continue
        for stmt in _statements(f.read_text(encoding="utf-8")):
            m = _ADD_COLUMN.match(stmt)
            # a database made before migrations were recorded may already have the column
            if m and m.group(2) in _columns(con, m.group(1)):
                continue
            con.execute(stmt)
        con.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)", (f.stem, time.time()))
        con.commit()
    con.close()
