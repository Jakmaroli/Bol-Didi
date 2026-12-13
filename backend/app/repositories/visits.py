"""All SQL on the visits table."""
import json
import time

from ..db.client import db


def save(vid, **cols):
    con = db()
    if con.execute("SELECT 1 FROM visits WHERE id=?", (vid,)).fetchone():
        sets = ", ".join(f"{k}=?" for k in cols)
        con.execute(f"UPDATE visits SET {sets} WHERE id=?", (*cols.values(), vid))
    else:
        cols = {"id": vid, "created": time.time(), **cols}
        con.execute(f"INSERT INTO visits ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    tuple(cols.values()))
    con.commit()
    con.close()


def get_own(vid, user_id):
    con = db()
    row = con.execute("SELECT * FROM visits WHERE id=? AND user_id=?", (vid, user_id)).fetchone()
    con.close()
    return row


def delete_draft(vid, user_id):
    """Delete the visit if it is this user's unconfirmed draft. Returns its audio_file row, or None."""
    con = db()
    row = con.execute("SELECT audio_file FROM visits WHERE id=? AND user_id=? AND status='draft'",
                      (vid, user_id)).fetchone()
    con.execute("DELETE FROM visits WHERE id=? AND user_id=? AND status='draft'", (vid, user_id))
    con.commit()
    con.close()
    return row


def confirmed_rows(user, since=0):
    """A worker sees her own visits; a supervisor sees every worker in her centre."""
    con = db()
    if user["role"] == "supervisor":
        rows = con.execute(
            "SELECT v.*, u.name AS worker_name, u.id AS worker_id FROM visits v JOIN users u ON u.id=v.user_id "
            "WHERE v.status='confirmed' AND u.centre_key=? AND v.recorded_at>=? ORDER BY v.recorded_at DESC",
            (user["centre_key"], since)).fetchall()
    elif user.get("demo") and user.get("session"):
        rows = con.execute(
            "SELECT v.*, ? AS worker_name, v.user_id AS worker_id FROM visits v WHERE v.status='confirmed' AND v.user_id=? "
            "AND v.session_token=? AND v.recorded_at>=? ORDER BY v.recorded_at DESC",
            (user["name"], user["id"], user["session"], since)).fetchall()
    else:
        rows = con.execute(
            "SELECT v.*, ? AS worker_name, v.user_id AS worker_id FROM visits v WHERE v.status='confirmed' AND v.user_id=? "
            "AND v.recorded_at>=? ORDER BY v.recorded_at DESC", (user["name"], user["id"], since)).fetchall()
    con.close()
    return [{"id": r["id"], "recorded_at": r["recorded_at"], "worker": r["worker_name"], "worker_id": r["worker_id"],
             **json.loads(r["record"])}
            for r in rows]


def active_workers(centre_key, since):
    """How many workers in the centre saved a visit since the given time."""
    con = db()
    n = con.execute(
        "SELECT COUNT(DISTINCT v.user_id) FROM visits v JOIN users u ON u.id=v.user_id "
        "WHERE v.status='confirmed' AND u.centre_key=? AND v.recorded_at>=?",
        (centre_key, since)).fetchone()[0]
    con.close()
    return n
