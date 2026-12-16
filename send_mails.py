"""Mail each participant their day pass QR code(s). Run this on your own computer.

Railway blocks outgoing mail on its free and hobby plans, so the mails go out from here.

    python send_mails.py --preview              write sample mails to the preview folder, send nothing
    python send_mails.py --test you@mail.com    send one sample to yourself
    python send_mails.py --send                 mail everyone who has not been mailed yet
"""
import argparse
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


SITE = "https://monolith.sbctems.tech"
CONTACT = "ieeetems.sairam@gmail.com"
EVENTS = {1: "Management Summit", 2: "Sprintathon"}
DATES = {1: "December 22nd", 2: "December 23rd"}


def day_line(day):
    return f"Day {day} - {DATES[day]} ({EVENTS[day]}), {HALLS[day]}"


def mail_text(ticket_type, name, email, phone, college, venue, day_lines):
    return f"""MONOLITH 2026
IEEE TEMS Sairam Chapter
{SITE}

Ticket Details
----------------------------------------
Ticket Type: {ticket_type}
Name: {name}
Email: {email}
Phone: {phone}
College: {college}

Notes
----------------------------------------
* This pass is valid for:
{day_lines}
  Venue: {venue}
* Your QR code is attached. Show the QR of that day at the entrance and carry your college ID.
* Do not share your QR code.
* For event details, please check out the site: {SITE}

For any queries or assistance
----------------------------------------
IEEE TEMS Sairam Chapter
{CONTACT}
"""


def build(person, sender, to):
    venue = os.environ.get("VENUE", "Sri Sairam Engineering College, Chennai")
    passes = person["passes"]
    days = " & ".join(f"Day {p['day']}" for p in passes)
    ticket = "Both Days Pass" if len(passes) > 1 else f"Day {passes[0]['day']} Pass"

    message = EmailMessage()
    message["Subject"] = f"MONOLITH: your {days} pass, participation confirmed"
    message["From"] = formataddr((os.environ.get("FROM_NAME", "MONOLITH | IEEE TEMS Sairam"), sender))
    message["To"] = to
    fields = [person.get(k) or "-" for k in ("name", "email", "phone", "college")]
    message.set_content(mail_text(ticket, *fields, venue, "\n".join("  " + day_line(p["day"]) for p in passes)))
    for p in passes:
        message.add_attachment(qr_png(f"MONOLITH|{p['token']}"), maintype="image", subtype="png",
                               filename=f"monolith-day{p['day']}-qr.png")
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
