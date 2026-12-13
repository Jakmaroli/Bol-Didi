"""All SQL on the sessions table. Tokens are stored hashed; callers pass the hash."""
from ..db.client import db


def user_for_token(token_hash, now):
    """The user behind an unexpired session, with the session's language and token."""
    con = db()
    row = con.execute("SELECT u.*, s.lang AS session_lang, s.token AS session FROM sessions s JOIN users u ON u.id=s.user_id "
                      "WHERE s.token=? AND s.expires>?", (token_hash, now)).fetchone()
    con.close()
    return row


def create(token_hash, user_id, expires, now):
    """Drop expired sessions, then add this one."""
    con = db()
    con.execute("DELETE FROM sessions WHERE expires<?", (now,))
    con.execute("INSERT INTO sessions (token, user_id, expires) VALUES (?,?,?)", (token_hash, user_id, expires))
    con.commit()
    con.close()


def delete(token_hash):
    con = db()
    con.execute("DELETE FROM sessions WHERE token=?", (token_hash,))
    con.commit()
    con.close()


def set_lang(token_hash, lang):
    con = db()
    con.execute("UPDATE sessions SET lang=? WHERE token=?", (lang, token_hash))
    con.commit()
    con.close()
