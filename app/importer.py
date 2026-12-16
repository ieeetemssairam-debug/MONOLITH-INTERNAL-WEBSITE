"""Load the Google Form export (.xlsx) into the database. Safe to run again with a newer export."""
import json
import re
import secrets
from collections import defaultdict
from datetime import datetime

import openpyxl

# our field -> start of the Google Form question (lower case)
COLUMNS = {
    "submitted": "timestamp",
    "name": "name",
    "email": "email",
    "phone": "whatsapp number",
    "college": "college",
    "reg_no": "register number",
    "year": "year of study",
    "department": "degree",
    "source": "how did you get to know",
    "category": "are you internal",
    "days": "which days",
    "txn_id": "enter the transaction id",
    "screenshot": "upload a screenshot",
}
LABELS = {
    "submitted": "Registered on", "name": "Name", "email": "Email", "phone": "WhatsApp",
    "college": "College", "reg_no": "Register no. / College ID", "year": "Year",
    "department": "Degree & Department", "source": "Heard via", "category": "Participant type",
    "days": "Days chosen", "txn_id": "Transaction ID", "screenshot": "Payment screenshot",
}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$")


def text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y %H:%M")
    return str(value).strip()


def key(value):
    return re.sub(r"\s+", "", text(value)).lower()


def days_from(answer):
    answer = answer.lower()
    return [d for d in (1, 2) if f"day {d}" in answer]


def read_rows(source):
    """Return (form rows, set of transaction IDs in the day-wise tab or None)."""
    book = openpyxl.load_workbook(source, data_only=True)
    sheet = book.worksheets[0]
    rows = sheet.iter_rows(values_only=True)
    titles = [text(h) for h in next(rows)]
    header = [t.lower() for t in titles]
    index = {}
    for field, prefix in COLUMNS.items():
        for i, title in enumerate(header):
            if title.startswith(prefix):
                index[field] = i
                break
    missing = [f for f in ("name", "email", "days") if f not in index]
    if missing:
        raise ValueError(f"The first sheet is missing these columns: {', '.join(missing)}")

    records = []
    for row in rows:
        record = {f: text(row[i]) if i < len(row) else "" for f, i in index.items()}
        # keep any other question too, under its own title
        record["extra"] = {titles[i].split("\n")[0].rstrip(" :"): text(v) for i, v in enumerate(row)
                           if i not in index.values() and i < len(titles) and titles[i] and text(v)}
        if record.get("name") and record.get("email"):
            records.append(record)

    listed = None
    if "Day Specific Tables" in book.sheetnames:
        table = list(book["Day Specific Tables"].iter_rows(values_only=True))
        columns = {i for row in table for i, v in enumerate(row) if text(v).lower() == "transaction id"}
        listed = {key(row[i]) for row in table for i in columns if i < len(row) and key(row[i])}
        listed.discard("transactionid")
    return records, listed


def import_workbook(conn, source):
    records, listed = read_rows(source)

    # one participant per email address; repeated submissions merge their days
    people = {}
    for record in records:
        email = key(record["email"])
        person = people.setdefault(email, {"days": set(), "txns": [], "record": record})
        person["record"] = record
        person["days"].update(days_from(record["days"]))
        if record.get("txn_id"):
            person["txns"].append(record["txn_id"])

    new_people = new_passes = 0
    for email, person in people.items():
        record = person["record"]
        txns = list(dict.fromkeys(person["txns"]))
        details = {LABELS[f]: v for f, v in record.items() if f != "extra" and v}
        details.update(record["extra"])
        if len(person["days"]) == 2:
            details[LABELS["days"]] = "Day 1 & Day 2"
        if len(txns) > 1:
            details[LABELS["txn_id"]] = ", ".join(txns)
        paid = None if listed is None else int(any(key(t) in listed for t in txns))
        values = (record["name"], record.get("phone"), record.get("college"), record.get("reg_no"),
                  record.get("year"), record.get("department"), ", ".join(txns),
                  json.dumps(details), paid)
        found = conn.one("SELECT id FROM participants WHERE email = ?", (email,))
        if found:
            pid = found["id"]
            conn.execute(
                "UPDATE participants SET name=?, phone=?, college=?, reg_no=?, year=?, department=?,"
                " txn_id=?, details=?, payment_listed=? WHERE id=?", values + (pid,))
        else:
            pid = conn.one(
                "INSERT INTO participants (name, phone, college, reg_no, year, department, txn_id,"
                " details, payment_listed, email) VALUES (?,?,?,?,?,?,?,?,?,?) RETURNING id",
                values + (email,))["id"]
            new_people += 1
        for day in sorted(person["days"]):
            if not conn.one("SELECT id FROM passes WHERE participant_id=? AND day=?", (pid, day)):
                conn.execute("INSERT INTO passes (participant_id, day, token) VALUES (?,?,?)",
                             (pid, day, secrets.token_urlsafe(12)))
                new_passes += 1

    set_flags(conn)
    return {
        "form_rows": len(records),
        "participants": len(people),
        "new_participants": new_people,
        "new_passes": new_passes,
        "flagged": conn.one("SELECT COUNT(*) AS n FROM participants WHERE flags <> ''")["n"],
    }


def set_flags(conn):
    """Things a volunteer (or organiser) should double-check. Flags never block check-in."""
    people = conn.all("SELECT id, name, email, txn_id, reg_no, payment_listed FROM participants")
    by_txn, by_reg = defaultdict(list), defaultdict(list)
    for p in people:
        for txn in (p["txn_id"] or "").split(","):
            if key(txn):
                by_txn[key(txn)].append(p)
        if key(p["reg_no"]):
            by_reg[key(p["reg_no"])].append(p)

    flags = defaultdict(list)
    for p in people:
        if p["payment_listed"] == 0:
            flags[p["id"]].append("Payment is not in the day-wise list: verify before entry")
        if not EMAIL_RE.match(p["email"]):
            flags[p["id"]].append("Email address looks invalid")
    for label, groups in (("Transaction ID", by_txn), ("Register number", by_reg)):
        for group in groups.values():
            for p in group:
                others = sorted({o["name"] for o in group if o["id"] != p["id"]})
                if others:
                    flags[p["id"]].append(f"{label} also used by {', '.join(others)}")
    for p in people:
        conn.execute("UPDATE participants SET flags=? WHERE id=?", ("\n".join(flags[p["id"]]), p["id"]))
