"""All SQL on the users table."""
import sqlite3

from ..db.client import db


class PhoneTaken(Exception):
    """The phone number already has an account."""


def _is_duplicate_phone(e: Exception) -> bool:
    # sqlite3 raises IntegrityError; libsql (Turso) raises a plain ValueError with the same message
    return isinstance(e, (sqlite3.IntegrityError, ValueError)) and "UNIQUE constraint failed: users.phone" in str(e)


def by_phone(phone):
    con = db()
    row = con.execute("SELECT * FROM users WHERE phone=?", (phone,)).fetchone()
    con.close()
    return row


def exists(phone) -> bool:
    con = db()
    row = con.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone()
    con.close()
    return bool(row)


def insert(name, phone, pin_hash, salt, role, centre, centre_key, lang, demo, created):
    """Raises PhoneTaken if the phone already has an account, on SQLite and on Turso alike."""
    con = db()
    try:
        cur = con.execute(
            "INSERT INTO users (name, phone, pin_hash, salt, role, centre, centre_key, lang, demo, created) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)", (name, phone, pin_hash, salt, role, centre, centre_key, lang, demo, created))
        con.commit()
        return cur.lastrowid
    except Exception as e:
        if _is_duplicate_phone(e):
            raise PhoneTaken(phone) from e
        raise
    finally:
        con.close()


def set_failed(user_id, failed, locked_until):
    con = db()
    con.execute("UPDATE users SET failed=?, locked_until=? WHERE id=?", (failed, locked_until, user_id))
    con.commit()
    con.close()


def set_lang(user_id, lang):
    con = db()
    con.execute("UPDATE users SET lang=? WHERE id=?", (lang, user_id))
    con.commit()
    con.close()


def team(centre_key, month_start):
    """Each worker in the centre: visits since month_start and the time of her last visit."""
    con = db()
    rows = con.execute(
        "SELECT u.id, u.name, u.lang, "
        "(SELECT COUNT(*) FROM visits v WHERE v.user_id=u.id AND v.status='confirmed' AND v.recorded_at>=?) AS month, "
        "(SELECT MAX(recorded_at) FROM visits v WHERE v.user_id=u.id AND v.status='confirmed') AS last "
        "FROM users u WHERE u.role='worker' AND u.centre_key=? ORDER BY month DESC, u.name",
        (month_start, centre_key)).fetchall()
    con.close()
    return rows
