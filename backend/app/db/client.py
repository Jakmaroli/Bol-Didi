"""Database connection: a local SQLite file, or Turso (hosted libSQL) when TURSO_* are set."""
import sqlite3

from ..core.config import DB_PATH, TURSO_TOKEN, TURSO_URL, _USE_TURSO

if _USE_TURSO:
    import libsql as _libsql  # type: ignore

    class _Row:
        __slots__ = ("_t", "_d")
        def __init__(self, row, desc):
            self._t = row
            self._d = {desc[i][0]: row[i] for i in range(len(desc))} if desc else {}
        def __getitem__(self, k):
            return self._t[k] if isinstance(k, int) else self._d[k]
        def keys(self):  return self._d.keys()
        def __iter__(self): return iter(self._t)

    class _Cur:
        def __init__(self, c):  self._c = c
        @property
        def lastrowid(self):    return self._c.lastrowid
        def fetchone(self):
            r = self._c.fetchone()
            return _Row(r, self._c.description) if r is not None else None
        def fetchall(self):
            d = self._c.description
            return [_Row(r, d) for r in self._c.fetchall()]
        def __iter__(self):
            return iter(self.fetchall())

    class _Con:
        def __init__(self, c):  self._c = c
        def execute(self, sql, params=()):
            return _Cur(self._c.execute(sql, params))
        def executescript(self, sql):
            for stmt in (s.strip() for s in sql.split(";") if s.strip()):
                self._c.execute(stmt)
        def commit(self):   self._c.commit()
        def close(self):    self._c.close()


def db():
    if _USE_TURSO:
        return _Con(_libsql.connect(database=TURSO_URL, auth_token=TURSO_TOKEN))
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con
