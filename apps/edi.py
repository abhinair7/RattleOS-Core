"""EDI files as companies send them to each other (ANSI X12), read into a plain table: orders (850), invoices (810), and what insurers and
practices exchange: whether somebody is insured (270, 271), prior authorizations (278) and claims (837). Below it, the messages between health
systems: HL7 version 2 and FHIR. Codes are said in words. A code
that isn't known here stays as it is, and nothing is guessed. The file is only read. It decides nothing about anybody's care."""

import csv
from datetime import date
import io
import json
import re

SETS = {"850": "Orders", "810": "Invoices", "270": "Insurance questions", "271": "Insurance answers", "278": "Prior authorizations", "837": "Claims"}
DECIDED = {"A1": "Approved", "A2": "Approved in part", "A3": "Not approved", "A4": "Still open", "A6": "Changed", "C": "Cancelled", "CT": "Call the insurer", "NA": "Not needed"}
KIND = {"HS": "Treatment", "AR": "Hospital stay", "SC": "Referral to a specialist"}
COVERED = {"1": "Insured", "6": "Not insured", "A": "Co-insurance", "B": "Co-payment", "C": "Deductible", "G": "Out-of-pocket limit", "I": "Not covered", "V": "Couldn’t be checked"}
LARGEST = 4_000_000


def day(said):
    """20270105, or the first day of 20270105-20270109."""
    said = said[:8]
    try:
        return date(int(said[:4]), int(said[4:6]), int(said[6:])).isoformat()
    except ValueError:
        return ""


def split(text):
    """The segments of a file, each as its parts. The file itself says which signs part them, at fixed places of its first line."""
    text = text.lstrip("\ufeff \r\n\t")
    if len(text) > LARGEST:
        raise ValueError("This file is too large. Split it.")
    if not text.startswith("ISA") or len(text) < 107:
        raise ValueError("This isn’t a whole EDI file. It has to begin with its ISA line.")
    part, end = text[3], text[105]
    if part.isalnum() or end.isalnum() or part == end:
        raise ValueError("The first line of this EDI file is damaged.")
    return [[p.strip() for p in s.strip().split(part)] for s in text.split(end) if s.strip()], text[104]


def name(s):
    """A person or a company, as NM1 has them: the last name, then the first."""
    return " ".join(x for x in (s[4] if len(s) > 4 else "", s[3] if len(s) > 3 else "") if x)


def at(s, n):
    return s[n] if len(s) > n else ""


def sold(rows, segments, kind):
    """Orders and invoices, one row for each line."""
    head, line = {}, None
    for s in segments:
        if s[0] == "BEG":
            head = {"Order number": at(s, 3), "Ordered on": day(at(s, 5))}
        elif s[0] == "BIG":
            head = {"Invoice": at(s, 2), "Invoiced on": day(at(s, 1)), "Order number": at(s, 4)}
        elif s[0] == "N1" and at(s, 1) in ("BY", "BT") and not head.get("Customer"):
            head["Customer"] = at(s, 2)
        elif s[0] == "DTM" and at(s, 1) in ("002", "010", "063") and line is None:
            head["Wanted by"] = day(at(s, 2))
        elif s[0] in ("PO1", "IT1"):
            codes = dict(zip(s[6::2], s[7::2]))
            line = {**head, "Part number": next((codes[k] for k in ("VP", "VN", "SK", "UP", "BP") if codes.get(k)), ""), "Product": "", "Quantity": at(s, 2), "Unit price": at(s, 4)}
            rows.append(line)
        elif s[0] == "PID" and line is not None and not line["Product"]:
            line["Product"] = at(s, 5)
        elif s[0] == "DTM" and line is not None and at(s, 1) in ("002", "010", "063"):
            line["Wanted by"] = day(at(s, 2))


def insured(rows, segments, kind, inner):
    """What insurers and practices exchange, one row for each question, decision or claim."""
    who, row, base = {}, None, {}

    def new(**more):
        nonlocal row
        row = {**who, **more}
        rows.append(row)
    for s in segments:
        if s[0] == "HL" and at(s, 3) in ("20", "21", "22", "23", "19") or s[0] == "CLM":
            row = None
        if s[0] == "BHT":
            base = {"Sent on": day(at(s, 4))}
            who.update(base)
        elif s[0] == "NM1":
            to = {"PR": "Insurer", "X3": "Insurer", "1P": "Practice", "85": "Practice", "FA": "Practice", "IL": "Patient", "QC": "Patient", "SJ": "Doctor", "82": "Doctor"}.get(at(s, 1))
            if to == "Patient":  # What was said of the patient before doesn't hold for the next.
                who = {k: v for k, v in who.items() if k in ("Sent on", "Insurer", "Practice")} | {"Patient": name(s), "Member number": at(s, 9)}
            elif to:
                (row if row is not None and to == "Doctor" else who)[to] = name(s)
                if row is not None and to != "Doctor":
                    row[to] = name(s)
        elif s[0] == "CLM":
            new(**{"Claim": at(s, 1), "Amount": at(s, 2)})
        elif s[0] == "UM":
            new(**{"What for": KIND.get(at(s, 1), at(s, 1)), "Decision": "", "Authorization": ""})
        elif s[0] == "HCR" and row is not None:
            row.update({"Decision": DECIDED.get(at(s, 1), at(s, 1)), "Authorization": at(s, 2)})
        elif s[0] == "EB":
            new(**{"Answer": COVERED.get(at(s, 1), at(s, 1)), "Plan": at(s, 5), "Amount": at(s, 7)})
        elif s[0] == "EQ":
            new(**{"Asked for service": at(s, 1)})
        elif s[0] == "DTP" and at(s, 1) in ("472", "291", "435", "AAH") and row is not None:
            row["Service on"] = day(at(s, 3))
        elif s[0] in ("SV1", "SV2") and row is not None:
            code = (at(s, 2) if s[0] == "SV2" else at(s, 1)).split(inner)
            row["Procedure"] = ", ".join(filter(None, (row.get("Procedure"), at(code, 1))))


def read(text):
    """The file as a table: what it is, and a CSV with a heading for each thing that it says."""
    segments, inner = split(text)
    sets, now = [], None
    for s in segments:
        if s[0] == "ST":
            now = (at(s, 1), [])
            sets.append(now)
        elif s[0] == "SE":
            now = None
        elif now:
            now[1].append(s)
    known = [(kind, held) for kind, held in sets if kind in SETS]
    if not known:
        raise ValueError(f"This EDI file holds {', '.join(sorted({k for k, _ in sets})) or 'nothing'}. Orders (850), invoices (810), insurance checks (270, 271), prior authorizations (278) and claims (837) are read here.")
    kind, rows = known[0][0], []
    for k, held in known:
        if k == kind:
            sold(rows, held, k) if k in ("850", "810") else insured(rows, held, k, inner)
    if not rows:
        raise ValueError("This EDI file has no lines to read.")
    heads = [c for c in dict.fromkeys(k for r in rows for k in r) if any(r.get(c) for r in rows)]
    out = io.StringIO()
    write = csv.writer(out, lineterminator="\n")
    write.writerow(heads)
    write.writerows([r.get(c, "") for c in heads] for r in rows)
    others = sorted({SETS.get(k, k) for k, _ in sets} - {SETS[kind]})
    return {"name": SETS[kind], "text": out.getvalue(), "others": others}


# Messages between health systems: HL7 version 2, which is pushed, and FHIR, which is asked for.

HL7 = {"ADT": "Arrivals and changes", "SIU": "Appointments", "ORU": "Results", "ORM": "Orders for tests", "MDM": "Documents", "DFT": "Charges"}
EVENT = {"A01": "Admitted", "A03": "Left", "A04": "Arrived", "A08": "Details changed", "A40": "Two records joined", "S12": "Booked", "S13": "Moved", "S14": "Changed", "S15": "Cancelled", "S26": "Didn’t come", "R01": "Result"}


def hl7(text):
    rows, row, now = [], None, None
    for line in re.split(r"[\r\n\x0b\x1c]+", text):
        if line.startswith("MSH") and len(line) > 8:
            bar, parts = line[3], line[4:8]
            f = line.split(bar)
            kind = (at(f, 8).split(parts[0]) + [""])[:2]  # The mark itself counts as the first field, so everything after MSH stands one earlier.
            now, row = {"Message": HL7.get(kind[0], kind[0]), "What happened": EVENT.get(kind[1], kind[1]), "Sent on": day(at(f, 6)[:8])}, None
            rows.append(now)
            row = now
        elif now is None or len(line) < 4 or line[3] != bar:
            continue
        else:
            f = line.split(bar)
            part = lambda i, n=0: at(at(f, i).split("~")[0].split(parts[0]), n)  # noqa: E731
            if f[0] == "PID":
                now.update({"Record number": part(3), "Patient": f"{part(5, 1)} {part(5)}".strip(), "Born on": day(part(7)[:8])})
            elif f[0] == "PV1":
                now.update({"Where": part(3), "Doctor": f"{part(7, 2)} {part(7, 1)}".strip()})
            elif f[0] == "SCH":
                now["Why"] = part(7, 1) or part(7)
            elif f[0] == "OBX":  # Each result gets a line of its own.
                if "Test" in row:
                    row = {k: v for k, v in now.items() if k not in ("Test", "Result", "Unit", "Out of range")}
                    rows.append(row)
                row.update({"Test": part(3, 1) or part(3), "Result": part(5), "Unit": part(6), "Out of range": {"H": "High", "L": "Low", "N": ""}.get(part(8), part(8))})
    return rows


def said(x):
    """What a FHIR value says in words, whichever of its many forms it has."""
    if isinstance(x, list):
        return ", ".join(filter(None, map(said, x)))
    if not isinstance(x, dict):
        return "" if x is None else str(x)
    if "family" in x or "given" in x:
        return f"{' '.join(x.get('given') or [])} {x.get('family') or ''}".strip()
    return str(x.get("text") or x.get("display") or said(x.get("coding")) or (f"{x.get('value', '')} {x.get('unit') or x.get('currency') or ''}".strip()) or x.get("reference") or x.get("code") or x.get("start") or "")


FIELDS = {"name": "Name", "status": "State", "birthDate": "Born on", "patient": "Patient", "subject": "Patient", "beneficiary": "Patient", "payor": "Insurer", "insurer": "Insurer", "subscriberId": "Member number", "code": "What", "valueQuantity": "Result", "valueString": "Result",
          "outcome": "Outcome", "preAuthRef": "Authorization", "total": "Amount", "created": "Made on", "effectiveDateTime": "On", "start": "Starts", "description": "About", "reasonCode": "Why", "identifier": "Number", "period": "From"}


def fhir(text):
    try:
        whole = json.loads(text)
    except ValueError as error:
        raise ValueError("This FHIR file is damaged. Ask for it again.") from error
    held = [e.get("resource") for e in whole.get("entry") or [] if isinstance(e, dict)] if whole.get("resourceType") == "Bundle" else [whole]
    held = [r for r in held if isinstance(r, dict) and r.get("resourceType")]
    names = {f"{r['resourceType']}/{r.get('id')}": said(r.get("name")) for r in held if r.get("name")}
    rows = []
    for r in held:
        row = {"Kind": re.sub(r"(?<=[a-z])(?=[A-Z])", " ", r["resourceType"])}
        for key, head in FIELDS.items():
            value = r.get(key)
            if value and head not in row:
                refs = [names[x["reference"]] for x in (value if isinstance(value, list) else [value]) if isinstance(x, dict) and x.get("reference") in names]
                row[head] = ", ".join(refs) or said([{"value": x.get("value")} for x in value] if key == "identifier" and isinstance(value, list) else value)
        rows.append(row)
    return rows


def any_(text):
    """A file of one of the three kinds as a table."""
    if len(text) > LARGEST:
        raise ValueError("This file is too large. Split it.")
    begins = text.lstrip("\ufeff\x0b \r\n\t")
    if begins.startswith("ISA"):
        return read(begins)
    rows, name = (hl7(begins), "Messages") if begins.startswith("MSH") else (fhir(begins), "Health records")
    if not rows:
        raise ValueError("This file holds nothing to read.")
    heads = [c for c in dict.fromkeys(k for r in rows for k in r) if any(r.get(c) for r in rows)]
    out = io.StringIO()
    write = csv.writer(out, lineterminator="\n")
    write.writerow(heads)
    write.writerows([r.get(c, "") for c in heads] for r in rows)
    return {"name": name, "text": out.getvalue(), "others": []}
