"""Read a dedicated synced Maildir and produce a private monthly findings file."""
import argparse
import base64
import csv
from datetime import date, timedelta
from email import policy
from email.errors import MessageError
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
import io
import json
import os
from pathlib import Path
import stat
import tempfile

from apps.mailreport import address, report


def previous(today):
    return (today.replace(day=1) - timedelta(days=1)).isoformat()[:7]


MAIL_ERRORS = (ValueError, TypeError, LookupError, AttributeError, OverflowError, RecursionError, MessageError)


def message(raw, people=None, month=None):
    """Read the declared author, calendar date and plain body. Ignore all attachments."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    if len(msg.get_all("From", [])) != 1 or len(msg.get_all("Date", [])) != 1:
        raise ValueError
    sender = address(str(msg["From"]))
    if people is not None and sender not in people:
        return None
    when = str(msg["Date"])
    day = parsedate_to_datetime(when).date()
    if month is not None and day.isoformat()[:7] != month:
        return None
    part = msg.get_body(preferencelist=("plain",))
    body = part.get_content(errors="strict") if part else ""
    subject = str(msg.get("Subject", ""))
    if (msg.defects or (part and part.defects) or len(body) > 12000 or len(subject) > 300
            or "\x00" in subject + body):
        raise ValueError
    return sender, when, subject, body


def import_messages(body):
    """Import only bytes selected in the file picker. Never accept a filesystem path."""
    files = body.get("messages")
    if set(body) != {"messages"} or not isinstance(files, list) or not 1 <= len(files) <= 100:
        raise ValueError("Select 1–100 saved .eml messages.")
    data = io.StringIO()
    writer = csv.writer(data)
    writer.writerow(["sender", "date", "subject", "body"])
    size = 0
    for index, encoded in enumerate(files, 1):
        if not isinstance(encoded, str) or not 0 < len(encoded) <= 1_333_336:
            raise ValueError(f"Check message {index}. Select saved mail under 1 MB combined.")
        try:
            raw = base64.b64decode(encoded, validate=True)
            size += len(raw)
            if size > 1_000_000:
                raise ValueError
            writer.writerow(message(raw))
        except MAIL_ERRORS:
            raise ValueError(f"Check message {index}. Include one From address and date per file and stay under 1 MB combined.") from None
        if data.tell() > 1_000_000:
            raise ValueError("Select fewer messages to keep the import under one million characters.")
    return {"csv": data.getvalue()}


def collect(folder, senders, month):
    people = sorted(set(address(s) for s in senders))
    data = io.StringIO()
    writer = csv.writer(data)
    writer.writerow(["sender", "date", "subject", "body"])
    selection = dict(month=month, senders=people)
    report(dict(selection, csv=data.getvalue()))  # validate before accessing mail
    skipped = 0
    count = 0
    for name in ("cur", "new"):
        directory = os.open(folder / name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for item in sorted(os.listdir(directory)):
                if item.startswith("."):
                    continue
                count += 1
                if count > 5000:
                    raise ValueError("Use a dedicated folder with at most 5,000 messages.")
                info = os.stat(item, dir_fd=directory, follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode) or info.st_size > 1_000_000:
                    skipped += 1
                    continue
                with os.fdopen(os.open(item, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory), "rb") as f:
                    raw = f.read(1_000_001)
                if len(raw) > 1_000_000:
                    skipped += 1
                    continue
                try:
                    row = message(raw, people, month)
                    if row is None:
                        continue
                except MAIL_ERRORS:
                    skipped += 1
                    continue
                writer.writerow(row)
                if data.tell() > 1_000_000:
                    raise ValueError("Reduce the selection to under one million characters.")
        finally:
            os.close(directory)
    result = report(dict(selection, csv=data.getvalue()))
    result.update(skipped_files=skipped, scope="Local Maildir snapshot, From header only. Sender identity is unverified. Dates follow each message. Plain text only. Rows refer to selected records. Check skipped files and missing bodies before relying on findings.")
    return result


def publish(result, output):
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = output / (result["month"] + ".json")
    if result["skipped_files"] or result["missing_findings"] or result["missing_senders"] or not result["matched"]:
        raise ValueError("Incomplete report. Check missing senders, skipped files and missing bodies with --preview.")
    with tempfile.NamedTemporaryFile(dir=output, mode="w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name, target)  # exclusive, atomic, never replace a reviewed report
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maildir", type=Path)
    parser.add_argument("--sender", action="append", required=True)
    parser.add_argument("--month", default=previous(date.today()))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--save-to", type=Path)
    args = parser.parse_args()
    try:
        result = collect(args.maildir, args.sender, args.month)
        counts = {key: result[key] for key in ("month", "matched", "duplicates", "missing_findings", "skipped_files")}
        print(dict(counts, missing_senders=len(result["missing_senders"]), selected_senders=len(result["groups"])))
        if args.save_to:
            print(publish(result, args.save_to))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
