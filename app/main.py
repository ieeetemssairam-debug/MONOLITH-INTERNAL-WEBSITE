"""MONOLITH passes: participant pass page, volunteer scanner API and organiser dashboard."""
import csv
import html
import io
import json
import os
import re
import secrets
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import qrcode
from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel

from . import db
from .importer import EMAIL_RE, import_workbook

STAFF_PIN = os.environ.get("STAFF_PIN", "")
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")
BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")
EVENT_DATES = {
    1: os.environ.get("DAY1_DATE", "2026-12-22"),
    2: os.environ.get("DAY2_DATE", "2026-12-23"),
}
HALLS = {1: "Tesla Hall", 2: "Apple Hall"}
IST = timezone(timedelta(hours=5, minutes=30))
STATIC = Path(__file__).parent / "static"

db.init()
app = FastAPI(title="MONOLITH passes", docs_url=None, redoc_url=None, openapi_url=None)


def now():
    return datetime.now(IST).isoformat(timespec="seconds")


# ---------- access control ----------
FAILS: dict[str, list[float]] = {}


def check_key(request: Request, given: str, allowed: list[str]):
    # Railway's proxy appends the real client address last
    ip = request.headers.get("x-forwarded-for", request.client.host).split(",")[-1].strip()
    recent = [t for t in FAILS.get(ip, []) if time.time() - t < 300]
    if len(recent) >= 20:
        raise HTTPException(429, "Too many wrong PINs. Wait 5 minutes.")
    if not any(k and secrets.compare_digest(given.encode(), k.encode()) for k in allowed):
        FAILS[ip] = recent + [time.time()]
        raise HTTPException(401, "Wrong PIN or key")


def staff(request: Request, x_key: str = Header("")):
    check_key(request, x_key, [STAFF_PIN, ADMIN_KEY])


def admin(request: Request, x_key: str = Header("")):
    check_key(request, x_key, [ADMIN_KEY])


# ---------- helpers ----------
def find_pass(conn, token):
    row = conn.one(
        "SELECT s.id AS pass_id, s.token, s.day, s.checked_in_at, s.checked_in_by, p.id AS pid,"
        " p.name, p.college, p.details, p.flags FROM passes s JOIN participants p ON p.id = s.participant_id"
        " WHERE s.token = ?", (token,))
    if not row:
        raise HTTPException(404, "This QR is not a MONOLITH pass")
    return row


def staff_view(conn, row):
    today = datetime.now(IST).date().isoformat()
    again = conn.one(f"SELECT {REENTRIES} AS n FROM passes s WHERE s.id = ?", (row["pass_id"],))["n"]
    return {
        "entries": 1 + again if row["checked_in_at"] else 0,
        "token": row["token"],
        "day": row["day"],
        "date": EVENT_DATES[row["day"]],
        "is_today": EVENT_DATES[row["day"]] == today,
        "name": row["name"],
        "details": json.loads(row["details"]),
        "flags": [f for f in row["flags"].split("\n") if f],
        "checked_in_at": row["checked_in_at"],
        "checked_in_by": row["checked_in_by"],
        "passes": conn.all(
            "SELECT day, token, checked_in_at FROM passes WHERE participant_id=? ORDER BY day", (row["pid"],)),
    }


def qr_bytes(token):
    buffer = io.BytesIO()
    qrcode.make(f"MONOLITH|{token}", box_size=10, border=3).save(buffer, format="PNG")
    return buffer.getvalue()


def qr_file(email, day):
    return re.sub(r"[^a-z0-9@._+-]", "_", email) + f"_day{day}.png"


def ticket_type(days):
    return "Both Days Pass" if len(days) > 1 else f"Day {min(days)} Pass"


# ---------- public ----------
@app.get("/")
def home():
    return FileResponse(STATIC / "scan.html")


@app.get("/scan")
def scan_page():
    return FileResponse(STATIC / "scan.html")


@app.get("/theme.css")
def theme():
    return FileResponse(STATIC / "theme.css", media_type="text/css")


@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html")


@app.get("/qr/{token}.png")
def qr_png(token: str):
    with db.connect() as c:
        find_pass(c, token)
    return Response(qr_bytes(token), media_type="image/png")


@app.get("/p/{token}", response_class=HTMLResponse)
def pass_page(token: str):
    """What the participant sees. Deliberately shows no phone, email or payment details."""
    with db.connect() as c:
        row = find_pass(c, token)
    if row["checked_in_at"]:
        at = datetime.fromisoformat(row["checked_in_at"]).strftime("%d %b, %I:%M %p")
        state, status = "in", f"&#10003; CHECKED IN<br><small>{at}</small>"
    else:
        state, status = "ok", "VALID &middot; show this at the gate"
    page = (STATIC / "pass.html").read_text(encoding="utf-8")
    for slot, value in {
        "{{day}}": str(row["day"]), "{{hall}}": HALLS[row["day"]],
        "{{date}}": datetime.fromisoformat(EVENT_DATES[row["day"]]).strftime("%A, %d %B"),
        "{{token}}": html.escape(token), "{{state}}": state, "{{status}}": status,
        # form answers go in last so text inside them is never treated as a slot
        "{{college}}": html.escape(row["college"] or ""), "{{name}}": html.escape(row["name"]),
    }.items():
        page = page.replace(slot, value)
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


# ---------- volunteers ----------
class Action(BaseModel):
    by: str = ""
    force: bool = False
    again: bool = False  # record a re-entry for someone already checked in


# re-entries of one pass since its last undo
REENTRIES = ("(SELECT COUNT(*) FROM checkin_log l WHERE l.pass_id = s.id AND l.action = 'again' AND l.id >"
             " COALESCE((SELECT MAX(u.id) FROM checkin_log u WHERE u.pass_id = s.id AND u.action = 'undo'), 0))")


@app.get("/api/pass/{token}", dependencies=[Depends(staff)])
def lookup(token: str):
    with db.connect() as c:
        return staff_view(c, find_pass(c, token))


@app.post("/api/pass/{token}/checkin", dependencies=[Depends(staff)])
def check_in(token: str, action: Action):
    with db.connect() as c:
        row = find_pass(c, token)
        if EVENT_DATES[row["day"]] != datetime.now(IST).date().isoformat() and not action.force:
            raise HTTPException(409, f"This is a Day {row['day']} pass, not valid today")
        # the WHERE clause makes this safe when two phones scan the same pass at once
        done = c.execute(
            "UPDATE passes SET checked_in_at=?, checked_in_by=? WHERE id=? AND checked_in_at IS NULL",
            (now(), action.by[:60], row["pass_id"])).rowcount
        result = "checked_in" if done else "again" if action.again else "already"
        if result != "already":
            c.execute("INSERT INTO checkin_log (pass_id, action, by_whom, at) VALUES (?,?,?,?)",
                      (row["pass_id"], "in" if done else "again", action.by[:60], now()))
        return {"result": result, **staff_view(c, find_pass(c, token))}


@app.post("/api/pass/{token}/undo", dependencies=[Depends(staff)])
def undo(token: str, action: Action):
    with db.connect() as c:
        row = find_pass(c, token)
        c.execute("UPDATE passes SET checked_in_at=NULL, checked_in_by=NULL WHERE id=?", (row["pass_id"],))
        c.execute("INSERT INTO checkin_log (pass_id, action, by_whom, at) VALUES (?,?,?,?)",
                  (row["pass_id"], "undo", action.by[:60], now()))
        return staff_view(c, find_pass(c, token))


@app.get("/api/search", dependencies=[Depends(staff)])
def search(q: str):
    """For people who cannot show their QR."""
    if len(q.strip()) < 3:
        return []
    like = f"%{q.strip().lower()}%"
    with db.connect() as c:
        return c.all(
            "SELECT s.token, s.day, s.checked_in_at, p.name, p.college FROM passes s"
            " JOIN participants p ON p.id = s.participant_id WHERE lower(p.name) LIKE ? OR p.email LIKE ?"
            " OR p.phone LIKE ? OR lower(p.reg_no) LIKE ? ORDER BY p.name, s.day LIMIT 20", (like,) * 4)


@app.get("/api/stats", dependencies=[Depends(staff)])
def stats():
    with db.connect() as c:
        days = c.all(
            "SELECT day, COUNT(*) AS passes, COUNT(checked_in_at) AS checked_in,"
            " COUNT(emailed_at) AS emailed FROM passes GROUP BY day ORDER BY day")
        again = {r["day"]: r["n"] for r in c.all(
            f"SELECT day, SUM(n) AS n FROM (SELECT s.day AS day, {REENTRIES} AS n FROM passes s) t GROUP BY day")}
        for d in days:
            d["reentries"] = int(again.get(d["day"]) or 0)
        return {"participants": c.one("SELECT COUNT(*) AS n FROM participants")["n"], "days": days}


# ---------- organisers ----------
@app.post("/api/admin/import", dependencies=[Depends(admin)])
def upload(file: UploadFile = File(...)):
    try:
        with db.connect() as c:
            return import_workbook(c, io.BytesIO(file.file.read()))
    except Exception as error:
        raise HTTPException(400, f"Could not import that file: {error}")


@app.get("/api/admin/checkins", dependencies=[Depends(admin)])
def checkins():
    """Everyone checked in so far, newest first."""
    with db.connect() as c:
        return c.all(
            f"SELECT p.name, p.college, p.reg_no, s.day, s.checked_in_at, s.checked_in_by, 1 + {REENTRIES} AS entries"
            " FROM passes s JOIN participants p ON p.id = s.participant_id"
            " WHERE s.checked_in_at IS NOT NULL ORDER BY s.checked_in_at DESC")


@app.get("/api/admin/mail-list", dependencies=[Depends(admin)])
def mail_list():
    """Everything send_mails.py needs, one entry per participant."""
    with db.connect() as c:
        rows = c.all(
            "SELECT p.id, p.name, p.email, p.phone, p.college, p.reg_no, p.payment_listed, s.day, s.token, s.emailed_at"
            " FROM participants p JOIN passes s ON s.participant_id = p.id ORDER BY p.id, s.day")
    people = {}
    for r in rows:
        person = people.setdefault(r["id"], {k: r[k] for k in
                                             ("id", "name", "email", "phone", "college", "reg_no", "payment_listed")}
                                   | {"passes": []})
        person["passes"].append({"day": r["day"], "token": r["token"], "emailed_at": r["emailed_at"],
                                 "url": f"{BASE_URL}/p/{r['token']}", "date": EVENT_DATES[r["day"]]})
    return list(people.values())


class Sent(BaseModel):
    participant_id: int


@app.post("/api/admin/mark-emailed", dependencies=[Depends(admin)])
def mark_emailed(sent: Sent):
    with db.connect() as c:
        c.execute("UPDATE passes SET emailed_at=? WHERE participant_id=?", (now(), sent.participant_id))
    return {"ok": True}


def safe_cell(value):
    """Stop form answers from running as formulas when the CSV is opened in Excel."""
    value = "" if value is None else str(value)
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


@app.get("/api/admin/export.csv", dependencies=[Depends(admin)])
def export():
    with db.connect() as c:
        rows = c.all(
            "SELECT p.name, p.email, p.phone, p.college, p.reg_no, p.year, p.department, p.txn_id, s.day,"
            " s.emailed_at, s.checked_in_at, s.checked_in_by,"
            f" CASE WHEN s.checked_in_at IS NULL THEN 0 ELSE 1 + {REENTRIES} END AS entries, p.flags FROM passes s"
            " JOIN participants p ON p.id = s.participant_id ORDER BY s.day, p.name")
    out = io.StringIO()
    if rows:
        writer = csv.writer(out)
        writer.writerow(rows[0].keys())
        writer.writerows([safe_cell(v) for v in r.values()] for r in rows)
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=monolith-attendance.csv"})


@app.get("/api/admin/mail-sheet.csv", dependencies=[Depends(admin)])
def mail_sheet():
    """One row per participant, for mail-merge tools: personal pass links and QR image links."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["name", "email", "days", "college", "register_no",
                     "day1_pass_link", "day1_qr_image", "day2_pass_link", "day2_qr_image",
                     "day1_qr_file", "day2_qr_file", "phone", "ticket_type"])
    for person in mail_list():
        if not EMAIL_RE.match(person["email"]):
            continue
        links = {p["day"]: [p["url"], f"{BASE_URL}/qr/{p['token']}.png"] for p in person["passes"]}
        row = [person["name"], person["email"], " & ".join(f"Day {d}" for d in sorted(links)),
               person["college"], person["reg_no"], *links.get(1, ["", ""]), *links.get(2, ["", ""]),
               *(qr_file(person["email"], d) if d in links else "" for d in (1, 2)),
               person["phone"], ticket_type(links)]
        writer.writerow([safe_cell(v) for v in row])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=monolith-mail-sheet.csv"})


@app.get("/api/admin/qr-codes.zip", dependencies=[Depends(admin)])
def qr_zip():
    """Every pass as a PNG named <email>_day<n>.png, matching the mail sheet."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for person in mail_list():
            for p in person["passes"]:
                archive.writestr(qr_file(person["email"], p["day"]), qr_bytes(p["token"]))
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": "attachment; filename=monolith-qr-codes.zip"})
