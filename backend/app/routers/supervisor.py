"""The supervisor's centre view, CSV export and the printable monthly register."""
import csv
import html
import io
import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from ..core.config import (
    L,
)
from ..core.security import (
    require_user,
)
from ..repositories import users, visits
from ..services.domain import (
    FIELDS,
    VACCINES,
)

router = APIRouter()


def month_start():
    t = time.localtime()
    return time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1))

@router.get("/api/team")
def team(request: Request):
    """Supervisor view: each worker in her centre, visits this month and the last visit."""
    user = require_user(request, "supervisor")
    rows = users.team(user["centre_key"], month_start())
    week = visits.active_workers(user["centre_key"], time.time() - 7 * 86400)
    workers = [dict(r) for r in rows]
    due = vaccines_due(user)
    return {"centre": user["centre"], "workers": workers, "due": due,
            "tiles": {"month": sum(w["month"] for w in workers), "active_week": week,
                      "due": sum(len(g["children"]) for g in due)}}

def child_key(r):
    return (r["worker_id"], " ".join(str(r.get("child_name") or "").lower().split()),
            " ".join(str(r.get("mother_name") or "").lower().split()))

def vaccines_due(user):
    """Children in the centre whose LATEST saved visit still lists vaccines_pending, grouped by vaccine."""
    latest = {}
    for r in sorted(visits.confirmed_rows(user), key=lambda r: r["recorded_at"]):  # oldest first, newest wins
        if r.get("child_name"):
            latest[child_key(r)] = r
    groups = {}
    for r in latest.values():
        for vac in r.get("vaccines_pending") or []:
            groups.setdefault(vac, []).append({"child": r["child_name"], "mother": r.get("mother_name"),
                                               "worker": r["worker"], "worker_id": r["worker_id"],
                                               "date": r["recorded_at"], "id": r["id"]})
    order = {v: i for i, v in enumerate(VACCINES)}
    return [{"vaccine": v, "children": sorted(c, key=lambda x: -x["date"])}
            for v, c in sorted(groups.items(), key=lambda kv: (order.get(kv[0], 99), kv[0]))]

@router.get("/api/export.csv")
def export_csv(request: Request):
    user = require_user(request)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "worker", *FIELDS])
    for r in visits.confirmed_rows(user):
        w.writerow([time.strftime("%Y-%m-%d", time.localtime(r["recorded_at"])), r["worker"],
                    *[", ".join(r[f]) if isinstance(r[f], list) else ("" if r[f] is None else r[f]) for f in FIELDS]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=boldidi_visits.csv"})

FAVICON = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='6' fill='%23C2255C'/%3E%3Crect x='9' y='4' width='6' height='10' rx='3' fill='%23fff'/%3E%3Cpath d='M6.5 11a5.5 5.5 0 0 0 11 0M12 16.5V20' stroke='%23fff' stroke-width='2' fill='none' stroke-linecap='round'/%3E%3C/svg%3E"

FONTS_LINK = ("https://fonts.googleapis.com/css2?family=Mukta:wght@400;700;800&family=Noto+Sans+Kannada:wght@400;700"
              "&family=Noto+Sans+Tamil:wght@400;700&family=Noto+Sans+Telugu:wght@400;700&family=Noto+Sans+Bengali:wght@400;700&display=swap")

@router.get("/register", response_class=HTMLResponse)
def register(request: Request):
    """Printable monthly register in the user's language. Print -> Save as PDF makes the PDF."""
    user = require_user(request)
    lang = user["lang"]
    t, f, e = L(lang)["register"], L(lang)["fields"], html.escape
    sup = user["role"] == "supervisor"
    rows = visits.confirmed_rows(user, since=month_start())
    cell = lambda v: "" if v is None else e(", ".join(v) if isinstance(v, list) else str(v))
    head = [t["date"]] + ([t["worker"]] if sup else []) + [f[k] for k in FIELDS]
    body = "".join(
        "<tr><td>" + time.strftime("%d-%m-%Y", time.localtime(r["recorded_at"])) + "</td>"
        + (f"<td>{cell(r['worker'])}</td>" if sup else "")
        + f"<td>{cell(r['mother_name'])}</td>"
        + f"<td><b>{cell(r['child_name'])}</b></td><td>{cell(r['age_months'])}</td><td>{cell(r['weight_kg'])}</td>"
        + f"<td>{cell(r['height_cm'])}</td><td>{cell(r['vaccines_done'])}</td><td><b>{cell(r['vaccines_pending'])}</b></td>"
        + f"<td>{cell(r['nutrition_status'])}</td></tr>" for r in rows)
    who = "" if sup else f"<span>{t['worker']}: <b>{e(user['name'])}</b></span>"
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t['title']}</title><link rel="icon" href="{FAVICON}"><link rel="stylesheet" href="{FONTS_LINK}">
<style>@page{{size:A4 landscape;margin:14mm}}body{{font-family:Mukta,'Noto Sans Kannada','Noto Sans Tamil','Noto Sans Telugu','Noto Sans Bengali',sans-serif;color:#121014;margin:24px}}
h1{{margin:0;font-size:26px}}.meta{{display:flex;flex-wrap:wrap;gap:12px 32px;margin:6px 0 14px;font-size:15px}}
.wrap{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{border:1px solid #12211D;padding:6px 8px;text-align:left}}
th{{background:#FCE4EE}}.sign{{display:flex;flex-wrap:wrap;gap:40px 80px;margin-top:56px}}.sign div{{flex:1 1 200px;border-top:1.5px solid #12211D;padding-top:6px;font-weight:700}}
@media print{{button{{display:none}}}}</style></head><body>
<button onclick="print()" style="float:right;font:inherit;padding:8px 16px">{t['print']}</button>
<div style="color:#C2255C;font-weight:700">Bol Didi · बोल दीदी</div><h1>{t['title']} · {time.strftime('%m-%Y')}</h1>
<div class="meta"><span>{t['centre']}: <b>{e(user['centre'])}</b></span>{who}<span>{t['total']}: <b>{len(rows)}</b></span></div>
<div class="wrap"><table><tr>{''.join(f'<th>{e(h)}</th>' for h in head)}</tr>{body}</table></div>
<p style="font-size:13px;color:#4A5A55">{t['note']}</p>
<div class="sign"><div>{t['signWorker']}</div><div>{t['signSupervisor']}</div></div></body></html>"""
