"""Mail each participant their day pass QR code(s). Run this on your own computer.

Railway blocks outgoing mail on its free and hobby plans, so the mails go out from here.

    python send_mails.py --preview              write sample mails to the preview folder, send nothing
    python send_mails.py --test you@mail.com    send one sample to yourself
    python send_mails.py --send                 mail everyone who has not been mailed yet
"""
import argparse
import html
import io
import os
import re
import smtplib
import ssl
import sys
import time
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

import httpx
import qrcode

ROOT = Path(__file__).parent
HALLS = {1: "Tesla Hall", 2: "Apple Hall"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$")


def load_env():
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                os.environ.setdefault(name.strip(), value.strip())


def need(name):
    value = os.environ.get(name, "")
    if not value:
        sys.exit(f"Set {name} in the .env file first (see .env.example).")
    return value


def qr_png(url):
    buffer = io.BytesIO()
    qrcode.make(url, box_size=8, border=3).save(buffer, format="PNG")
    return buffer.getvalue()


def nice_date(iso):
    return datetime.fromisoformat(iso).strftime("%A, %d %B %Y")


FONT = "font-family:'Instrument Sans',Arial,sans-serif"
SITE = "https://monolith.sbctems.tech"
CONTACT = "ieeetems.sairam@gmail.com"
EVENTS = {1: "Management Summit", 2: "Sprintathon"}


def mail_block(day, date, image, link):
    return f"""
<div style="border-top:1px solid #332a45;padding:18px 0;text-align:center">
  <div style="color:#b791ef;font-weight:bold;letter-spacing:1px">Day {day} - {date} ({EVENTS[day]})</div>
  <div style="color:#f8f8ff;margin:4px 0 14px">{HALLS[day]}</div>
  <div style="background:#ffffff;border-radius:14px;padding:8px;display:inline-block">
    <img src="{image}" width="220" height="220" alt="Day {day} QR code" style="display:block"></div>
  <div style="margin-top:12px"><a href="{link}" style="color:#b791ef">Open this pass online</a></div>
</div>"""


def mail_html(ticket_type, name, email, phone, college, venue, blocks):
    rows = "".join(
        f'<tr><td style="padding:4px 14px 4px 0;color:#aaa3b8;vertical-align:top">{label}</td>'
        f'<td style="padding:4px 0;color:#f8f8ff;word-break:break-word">{value}</td></tr>'
        for label, value in (("Ticket Type", ticket_type), ("Name", name), ("Email", email),
                             ("Phone", phone), ("College", college)))
    return f"""<html><body style="margin:0;background:#07040d;{FONT}">
<div style="background:#07040d;color:#f8f8ff;padding:24px 12px">
<div style="max-width:480px;margin:auto;background:#1e1925;border:1px solid #5f279e;border-radius:20px;padding:22px">
  <div style="text-align:center">
    <div style="font-size:40px;font-weight:900;letter-spacing:-2px;color:#b791ef">MONOLITH 2026</div>
    <div style="color:#aaa3b8">IEEE TEMS Sairam Chapter</div>
    <div style="margin-top:4px"><a href="{SITE}" style="color:#b791ef">{SITE}</a></div>
  </div>
  <p>Hi <b>{name}</b>, your participation is <b>confirmed</b>.</p>
  <h3 style="margin:18px 0 6px;color:#f8f8ff">Ticket Details</h3>
  <table style="border-collapse:collapse;font-size:14px">{rows}</table>
  <div style="margin-top:16px">{blocks}</div>
  <div style="border-top:1px solid #332a45;padding-top:12px;font-size:14px;color:#aaa3b8">
    <b style="color:#f8f8ff">Notes</b>
    <ul style="padding-left:18px;margin:8px 0">
      <li>Venue: {venue}</li>
      <li>Show the QR code of that day at the entrance and carry your college ID</li>
      <li>Do not share your QR code</li>
      <li>Event details: <a href="{SITE}" style="color:#b791ef">{SITE}</a></li>
    </ul>
    <p>For any queries or assistance<br>IEEE TEMS Sairam Chapter<br>{CONTACT}</p>
  </div>
</div></div></body></html>"""


def build(person, sender, to):
    venue = os.environ.get("VENUE", "Sri Sairam Engineering College, Chennai")
    passes = person["passes"]
    days = " & ".join(f"Day {p['day']}" for p in passes)
    noun = "passes" if len(passes) > 1 else "pass"

    message = EmailMessage()
    message["Subject"] = f"MONOLITH: your {days} {noun}, participation confirmed"
    message["From"] = formataddr((os.environ.get("FROM_NAME", "MONOLITH | IEEE TEMS Sairam"), sender))
    message["To"] = to

    plain = [f"Hi {person['name']},", "",
             f"Your participation in MONOLITH is confirmed for {days}.", f"Venue: {venue}", ""]
    plain += [f"Day {p['day']} ({nice_date(p['date'])}, {HALLS[p['day']]}): {p['url']}" for p in passes]
    plain += ["", "Show the QR code for that day at the entrance. Each QR admits one person once.",
              "Do not share it.", "", "Team MONOLITH"]
    message.set_content("\n".join(plain))

    blocks = "".join(mail_block(p["day"], nice_date(p["date"]), f"cid:day{p['day']}", html.escape(p["url"]))
                     for p in passes)
    ticket = "Both Days Pass" if len(passes) > 1 else f"Day {passes[0]['day']} Pass"
    fields = [html.escape(person.get(k) or "-") for k in ("name", "email", "phone", "college")]
    message.add_alternative(mail_html(ticket, *fields, html.escape(venue), blocks), subtype="html")

    body = message.get_payload()[1]
    for p in passes:
        body.add_related(qr_png(f"MONOLITH|{p['token']}"), "image", "png", cid=f"<day{p['day']}>",
                         filename=f"monolith-day{p['day']}-pass.png", disposition="inline")
    return message


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--test", metavar="ADDRESS")
    mode.add_argument("--send", action="store_true")
    parser.add_argument("--only-listed", action="store_true", help="skip people missing from the day-wise list")
    parser.add_argument("--limit", type=int, default=450, help="Gmail allows about 500 a day")
    args = parser.parse_args()

    load_env()
    base = need("BASE_URL").rstrip("/")
    api = httpx.Client(base_url=base, headers={"X-Key": need("ADMIN_KEY")}, timeout=30)
    response = api.get("/api/admin/mail-list")
    if response.status_code != 200:
        sys.exit(f"Server said {response.status_code}: {response.text}")
    people = response.json()
    if not people:
        sys.exit("No participants yet. Import the spreadsheet on the /admin page first.")
    sender = os.environ.get("SMTP_USER", "ieeetems.sairam@gmail.com")

    if args.preview:
        folder = ROOT / "preview"
        folder.mkdir(exist_ok=True)
        samples = {len(p["passes"]): p for p in people}  # one single-day and one two-day sample
        for count, person in samples.items():
            path = folder / f"sample-{count}-pass.eml"
            path.write_bytes(bytes(build(person, sender, person["email"])))
            print("Wrote", path)
        return

    if not args.test and base.startswith("http://"):
        sys.exit("BASE_URL is a local address. Point it at your Railway https address before mailing.")

    if args.test:
        queue = [max(people, key=lambda p: len(p["passes"]))]
    else:
        queue, skipped = [], []
        for person in people:
            if all(p["emailed_at"] for p in person["passes"]):
                continue
            if args.only_listed and person["payment_listed"] == 0:
                continue
            (queue if EMAIL_RE.match(person["email"]) else skipped).append(person)
        for person in skipped:
            print(f"SKIPPED, bad email address: {person['name']} <{person['email']}>")
        queue = queue[: args.limit]
        if not queue:
            return print("Everyone has already been mailed.")
        if input(f"Send {len(queue)} mails from {sender}? Type YES: ") != "YES":
            return print("Nothing sent.")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as smtp:
        smtp.login(sender, need("SMTP_APP_PASSWORD").replace(" ", ""))
        failed = 0
        for number, person in enumerate(queue, 1):
            to = args.test or person["email"]
            try:
                smtp.send_message(build(person, sender, to))
            except smtplib.SMTPServerDisconnected:
                sys.exit("Gmail closed the connection. Run --send again, it continues where it stopped.")
            except smtplib.SMTPException as error:
                failed += 1
                print(f"[{number}/{len(queue)}] FAILED {to}: {error}")
                continue
            if not args.test:
                api.post("/api/admin/mark-emailed", json={"participant_id": person["id"]}).raise_for_status()
            print(f"[{number}/{len(queue)}] sent to {to}")
            time.sleep(float(os.environ.get("SEND_DELAY", "2")))
    print(f"Done. {len(queue) - failed} sent, {failed} failed.")


if __name__ == "__main__":
    main()
