"""Local monthly report for an explicitly supplied CSV export of email findings.

This is not an inbox connector, does not fetch or send messages and runs no model.
"""
import csv
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from email.headerregistry import HeaderRegistry
import io
import re


def address(value):
    value = value.strip()
    if not value or any(c in value for c in "\r\n\x00"):
        raise ValueError("Use one complete sender email address.")
    try:
        header = HeaderRegistry()("From", value)
        if header.defects or len(header.addresses) != 1 or any(g.display_name for g in header.groups):
            raise ValueError
        addr = header.addresses[0].addr_spec
    except (ValueError, IndexError, TypeError, AttributeError):
        raise ValueError("Use one complete sender email address.") from None
    # Strict matching against normalized complete email addresses, not display names or substrings.
    if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", addr):
        raise ValueError("Use a complete sender email address.")
    return addr.casefold()


def read(raw):
    if not isinstance(raw, str) or not 0 < len(raw) <= 1_000_000:
        raise ValueError("Provide a CSV export of up to one million characters.")
    try:
        rows = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")), strict=True)
        aliases = {"sender": ("sender", "from", "from address"), "date": ("date", "received", "received date", "sent date"),
                   "subject": ("subject",), "findings": ("findings", "body", "text", "message")}
        headers = rows.fieldnames or []
        if len(set(headers)) != len(headers):
            raise ValueError("CSV column headings must be unique.")
        fields = {key: [h for h in headers if h.strip().casefold() in choices] for key, choices in aliases.items()}
        if any(len(matches) != 1 for matches in fields.values()):
            raise ValueError("CSV needs one unambiguous sender/from, date/received, subject and findings/body column.")
        out = []
        for n, row in enumerate(rows, 2):
            if n > 5001:
                raise ValueError("Use at most 5,000 email rows per report.")
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV row {n} has missing or extra columns.")
            row = {key: row[matches[0]] for key, matches in fields.items()}
            try:
                raw_date = row["date"].strip()
                try:
                    day = date.fromisoformat(raw_date)
                except ValueError:
                    try:
                        day = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()
                    except ValueError:
                        day = parsedate_to_datetime(raw_date).date()
                sender = address(row["sender"])
            except (ValueError, TypeError, AttributeError, OverflowError):
                raise ValueError(f"CSV row {n} needs an email address and an ISO or RFC email date.") from None
            subject, findings = row["subject"].strip(), row["findings"].strip()
            if len(subject) > 300 or len(findings) > 12000:
                raise ValueError(f"CSV row {n} exceeds the subject or findings limit.")
            out.append({"sender": sender, "date": day.isoformat(), "timestamp": raw_date, "subject": subject, "findings": findings, "row": n})
        return out
    except csv.Error as error:
        raise ValueError("The CSV is malformed.") from error


def report(body):
    rows = read(body.get("csv"))
    month = body.get("month")
    if not isinstance(month, str) or not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ValueError("Choose a month.")
    try:
        date.fromisoformat(month + "-01")
    except ValueError:
        raise ValueError("Choose a valid month.") from None
    senders = body.get("senders")
    if (not isinstance(senders, list) or not 1 <= len(senders) <= 50
            or any(not isinstance(s, str) for s in senders)):
        raise ValueError("Choose 1–50 exact sender addresses.")
    people = sorted(set(address(s) for s in senders))
    grouped = {s: [] for s in people}
    known = set()
    duplicates = 0
    for row in sorted(rows, key=lambda r: (r["date"], r["row"])):
        if row["sender"] not in grouped or not row["date"].startswith(month + "-"):
            continue
        key = (row["sender"], row["timestamp"], row["subject"], row["findings"])
        if key in known:
            duplicates += 1
            continue
        known.add(key)
        grouped[row["sender"]].append(row)
    return {"month": month, "groups": [{"sender": s, "messages": grouped[s]} for s in people],
            "missing_senders": [s for s in people if not grouped[s]],
            "matched": sum(map(len, grouped.values())), "duplicates": duplicates,
            "missing_findings": sum(not r["findings"] for group in grouped.values() for r in group),
            "scope": "Selected CSV rows only; dates use the calendar date in each record. Exact duplicate rows collapsed; no external mailbox, AI inference, or sending."}


def inspect(body):
    rows = read(body.get("csv"))
    return {"senders": sorted(set(r["sender"] for r in rows)), "rows": len(rows)}
