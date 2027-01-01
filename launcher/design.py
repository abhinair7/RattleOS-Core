"""How Mello designs something large, such as the move of a database into a cloud. It reads the requirements out of the sentence, does the arithmetic,
decides, and says what it turned down, how to go back, and the one thing that would change its mind. No model takes part, so the same words give the same design.

What a maker offers changes. What is said here about AWS, Azure and Google Cloud was looked up in their own documentation in December 2026.
"""

from math import ceil, log
import re

WANT = re.compile(r"(?i)\b(?:design|architect\w*|migrat\w+|moderni[sz]\w+|re-?platform|lift and shift)\b|\b(?:move|bring|get|transfer|copy|put)\b.{0,90}\b(?:to|into|onto|out of|off)\b.{0,40}\b(?:cloud|aws|azure|google cloud|gcp|s3|blob)\b"
                  r"|\bhow (?:should|do|would|can|could) (?:we|i|you)\b.{0,40}\b(?:set up|structure|organi[sz]e|split|separate|build)\b.{0,60}\b(?:accounts?|subscriptions?|tenants?|cloud|saas|platform)\b")
MADE = re.compile(r"(?i)\bdesign (?:a|an|the|our|my|me a)?\s*(?:logo|poster|flyer|brochure|label|part|bracket|board|pcb|circuit|housing|enclosure|card|page|website|form|survey|room|kitchen|product)\b")  # Other people design that.
CLOUDS = {"aws": r"\baws\b|\bamazon\b|\bs3\b|\brds\b|\bec2\b|redshift", "azure": r"\bazure\b", "google": r"google cloud|\bgcp\b|bigquery|cloud sql"}
NAMES = {"aws": "AWS", "azure": "Azure", "google": "Google Cloud"}
UNIT = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "day": 86400, "week": 604800, "month": 2629800}
COUNT = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"a": 1, "an": 1, "half an": .5}
AMOUNT = r"(\d[\d,]*(?:\.\d+)?|half an|" + "|".join(k for k in COUNT if k != "half an") + r")"
SPAN = AMOUNT + r"[ -]*(second|sec|minute|min|hour|day|week|month)s?\b"
FREE = .8  # A line isn't given away whole. A fifth stays for everybody's work.


def number(t):
    return COUNT[t.lower()] if t.lower() in COUNT else float(t.replace(",", ""))


def span(text, *ways):
    """Seconds, from the first way of saying it that stands in the text."""
    for way in ways:
        if m := re.search(way.replace("SPAN", SPAN), text, re.I):
            return number(m[1]) * UNIT[m[2].lower()]
    return None


def read(text):
    """What the sentence says about size, line, time and people. What it doesn't say is None, and is never made up silently."""
    t = " ".join(str(text).replace("\u2019", "'").split())
    size, line = re.search(r"(?i)" + AMOUNT + r" ?(gb|tb|pb|gigabytes?|terabytes?|petabytes?)\b(?!\s*(?:/s|per sec))", t), re.search(r"(?i)(\d[\d,.]*) ?-?(m|g)(?:bit(?:/s|ps| per second|s per second)?|bps|b/s)\b", t)
    many = lambda what: (m := re.search(r"(?i)(\d[\d,.]*) ?(thousand|million|billion|k|m)? (?:\w+ ){0,2}?(?:" + what + r")\b", t)) and int(float(m[1].replace(",", "")) * {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9}.get((m[2] or "").lower(), 1)) or None  # noqa: E731
    down = 0 if re.search(r"(?i)\b(?:no|zero|without(?: any)?) (?:downtime|interruption|outage)\b", t) else span(t, r"SPAN(?: of)? (?:down|offline|outage|interruption)", r"(?:down|offline|stop\w*|closed|outage)(?:time)?(?: \w+){0,4}? (?:for |to |under |than |of |is )?SPAN")
    return {
        "text": t, "cloud": next((k for k, w in CLOUDS.items() if re.search(w, t, re.I)), None),
        "size": number(size[1]) * {"g": 1e9, "t": 1e12, "p": 1e15}[size[2][0].lower()] if size else None,
        "line": float(line[1].replace(",", "")) * {"m": 1e6, "g": 1e9}[line[2].lower()] if line else None,
        "down": down, "back": span(t, r"(?:back|up again|recover\w*|restored?|rto)(?: \w+){0,3}? (?:within|in|of|under|than) SPAN", r"rto\D{0,12}SPAN"),
        "lose": 0 if re.search(r"(?i)\b(?:lose|losing) (?:no|nothing|not? (?:a |any )?)", t) else span(t, r"(?:lose|loses|losing|loss|rpo)\b(?: \w+){0,5}? SPAN", r"rpo\D{0,12}SPAN"),
        "by": span(t, r"(?:within|in|have) SPAN(?! (?:of|down|after))"), "users": many("users?|people|visitors?|customers|employees"), "accounts": many("accounts?|subscriptions?"), "papers": many("documents?|papers?|files?|pdfs?|pages?"),
        "tenants": many("tenants?|clients?|companies|customers"),
        "law": next((n for n, w in (("HIPAA", r"\bhipaa\b|\bphi\b|patient|\bclaims?\b.{0,40}health"), ("GDPR", r"\bgdpr\b"), ("PCI DSS", r"\bpci\b|card (?:data|numbers?)"), ("SOC 2", r"soc ?2")) if re.search(w, t, re.I)), None),
    }


def lasts(s):
    if s < 90:
        return f"{max(1, round(s))} seconds"
    for name, one in (("minute", 60), ("hour", 3600), ("day", 86400)):
        n = s / one
        if n < {"minute": 90, "hour": 48, "day": 1e9}[name]:
            shown = f"{n:.1f}".rstrip("0").rstrip(".") if n < 10 else f"{n:,.0f}"
            return f"{shown} {name}{'' if shown == '1' else 's'}"


def much(b):
    n, u = (b / 1e15, "PB") if b >= 1e15 else (b / 1e12, "TB") if b >= 1e12 else (b / 1e9, "GB")
    return f"{n:,.0f} {u}" if n >= 10 or n == int(n) else f"{n:.1f} {u}"


def speed(b):
    return f"{b / 1e9:.1f} Gbit/s".replace(".0 ", " ") if b >= 1e9 else f"{b / 1e6:,.0f} Mbit/s"


travel = lambda size, line: size * 8 / (line * FREE)  # noqa: E731  Seconds that a size takes over a line.
BASES = (("Oracle", r"\boracle\b"), ("SQL Server", r"sql server|\bmssql\b"), ("Db2", r"\bdb2\b"), ("MySQL", r"\bmysql\b|mariadb"), ("PostgreSQL", r"postgres\w*"), ("database", r"\bdatabases?\b"))
KEEPS = {  # Where a database goes when it stays what it is, by cloud. A maker's own managed one before a machine of one's own.
    "aws": {"Oracle": "RDS for Oracle", "SQL Server": "RDS for SQL Server", "Db2": "RDS for Db2", "MySQL": "Aurora MySQL", "PostgreSQL": "Aurora PostgreSQL", "database": "RDS, with the same maker as now"},
    "azure": {"Oracle": "Oracle Database@Azure", "SQL Server": "Azure SQL Managed Instance", "Db2": "Db2 on virtual machines", "MySQL": "Azure Database for MySQL", "PostgreSQL": "Azure Database for PostgreSQL", "database": "the managed one of the same maker"},
    "google": {"Oracle": "Oracle Database@Google Cloud", "SQL Server": "Cloud SQL for SQL Server", "Db2": "Db2 on virtual machines", "MySQL": "Cloud SQL for MySQL", "PostgreSQL": "Cloud SQL or AlloyDB", "database": "the managed one of the same maker"},
}
FOLLOWS = {"aws": "Database Migration Service", "azure": "Azure Database Migration Service, or the link feature for SQL Server", "google": "Database Migration Service"}


def database(f):
    if not (kind := next((n for n, w in BASES if re.search(w, f["text"], re.I)), None)) or not re.search(r"(?i)\b(?:mov\w+|migrat\w+|bring|get|transfer|moderni\w+|replatform)\b", f["text"]):
        return None
    cloud, down = f["cloud"] or "aws", f["down"] if f["down"] is not None else 4 * 3600
    to, copy = KEEPS[cloud][kind], f["size"] and f["line"] and travel(f["size"], f["line"])
    change = 40 * 60  # Stop writing 5, wait for the last changes 5, compare 10, point the programs over and try them 20.
    alive = down < (copy or 0) + change or f["down"] == 0 or not copy
    say = f"Copy it while it goes on working, and change over in about {lasts(change)}." if alive else f"Close it for {lasts(copy + change)}, copy it once, and open it there."
    fits = "You didn’t say how long it may be away, so tell me if that is too long." if f["down"] is None else "That fits into what you allow." if down >= change else f"You allow {lasts(down) if down else 'none'}, so for those minutes people can read and not write, and we rehearse until it is quick enough."
    more = " ".join(filter(None, (
        f"{much(f['size'])} take {lasts(copy)} on your line, with a fifth of it left free." if copy else "How long the copy takes depends on its size and on your line, and I don’t have both.",
        "Each change follows by itself until the last day." if alive else None, fits,
        f"Take it to {to} as it is. Leave {kind} later, if at all: two changes at once, and nobody finds the fault." if kind in ("Oracle", "SQL Server", "Db2") else f"Take it to {to}, and change nothing else at the same time.")))
    logs = f"The old database has to keep its logs for {ceil(1.5 * copy / 86400)} days, or the changes break off in the middle." if copy and alive else None
    return {"say": say, "more": more, "rows": [r for r in (
        ["Goes to", f"{to}, with a second copy in step in another zone"],
        ["Copied by", f"{FOLLOWS[cloud]}: everything once, then each change" if alive else "The maker’s own export and import, which is the quickest for one copy"],
        ["Not copied by it", "Further indexes, foreign keys, users and procedures. Bring them over by script, and before the last day"] if alive and cloud == "aws" else None,
        ["Way there", "An encrypted connection, and never an open database port"],
        ["Checked by", "Rows and sums of each table on both sides, and ten reports that people know by heart"],
        ["Way back", "From the first minute the changes run back to the old one, for two weeks. Nobody switches it off before that"],
        ["Turned down", f"Rewriting it for another database now. It saves the {kind} licence and costs months" if kind in ("Oracle", "SQL Server", "Db2") else "A machine of your own with the database on it. You would patch it yourselves for ever"],
        ["Mind", logs] if logs else None) if r],
        "ask": "What else reads or writes this database, such as reports, files at night and other programs?", "first": "Rehearse the whole change-over once with last night’s copy, and take the time."}


def files(f):
    if not f["size"] or not re.search(r"(?i)\b(?:files?|nas|share|archive|backups?|images?|videos?|scans?|tapes?|folders?|data)\b", f["text"]):
        return None
    cloud, tool = f["cloud"] or "aws", {"aws": "DataSync", "azure": "Azure Storage Mover or AzCopy", "google": "Storage Transfer Service"}[f["cloud"] or "aws"]
    if not f["line"]:
        return {"say": "It depends on your line, and you didn’t name it.", "more": f"{much(f['size'])} take {lasts(travel(f['size'], 1e9))} at 1 Gbit/s and {lasts(travel(f['size'], 1e10))} at 10, with a fifth left free.", "rows": [["Copied by", f"{tool}, which checks each file and goes on where it broke off"]], "ask": "How fast is your line, going out?", "first": "Measure it at noon and at night."}
    copy, need = travel(f["size"], f["line"]), f["by"] and f["size"] * 8 / (f["by"] * FREE)
    late = f["by"] and copy > f["by"]
    truck = {"aws": "By lorry: AWS gives its Snowball devices to no new customers any more. A Data Transfer Terminal takes your own disks, for customers with Enterprise Support",
             "azure": "By lorry, with an Azure Data Box of 120 or 525 TB. It pays off when the line would take more than about two weeks", "google": "By lorry, with a Transfer Appliance. It pays off when the line would take more than about two weeks"}[cloud]
    if late:
        fast = {"aws": "Rent more line for a month", "azure": "Order a Data Box", "google": "Order a Transfer Appliance"}[cloud]
        say, more = f"Your line can’t do it: it takes {lasts(copy)}, and you have {lasts(f['by'])}.", f"You need {speed(need)} for it. {fast}, or send what was opened in the last two years first, which is mostly a small part, and the rest after the day."
    else:
        say, more = f"Send it over your line. It takes {lasts(copy)}.", ("That leaves " + lasts(f["by"] - copy) + " to spare. " if f["by"] else "") + "A fifth of the line stays free for everybody’s work. Start with what nobody has opened for years, and end with what changes daily."
    return {"say": say, "more": more, "rows": [["Copied by", f"{tool}, which checks each file and goes on where it broke off"], ["Then", "Run it again for what changed, until a run takes minutes. Then change over"],
            ["Kept in", {"aws": "S3 Intelligent-Tiering, since nobody knows yet what is read again", "azure": "Blob storage, cool, and archive by rule after 180 days", "google": "Cloud Storage with Autoclass"}[cloud]],
            ["Safe by", "No public access, a version of each file, and a lock against deleting for what the law wants kept"], ["Turned down" if not (late and cloud != "aws") else "The device", truck], ["Way back", "The old store stays readable, and unwritten, for 30 days"]],
            "ask": "How much of it was opened in the last two years?", "first": "Copy one folder of 100 GB and take the time. Many small files are slower than the arithmetic says."}


def app(f):
    if not re.search(r"(?i)\b(?:shop|web ?site|web ?app\w*|app|application|platform|portal|service|system|api)\b", f["text"]) or f["back"] is None and f["lose"] is None and not f["users"]:
        return None
    cloud, back, lose = f["cloud"] or "aws", f["back"] if f["back"] is not None else 4 * 3600, f["lose"] if f["lose"] is not None else 3600
    way = 0 if back >= 86400 and lose >= 86400 else 1 if back >= 4 * 3600 else 2 if back >= 5 * 60 else 3
    WAYS = (("Keep copies, and build it anew from them.", "A copy each night in a second region", "costs next to nothing while nothing happens"), ("Keep the data ready in a second region, and start the rest when needed.", "Only the data runs there", "costs a small part of the real thing"),
            ("Keep a small copy of everything running in a second region.", "It runs small, and grows within minutes when it takes over", "costs a good part of the real thing"), ("Run it in two regions at once.", "Both serve people, and one can carry all", "costs twice, and every write needs a rule for two at once"))
    store = {"aws": "Aurora with a copy in two more zones, and Global Database into the second region, mostly less than a second behind", "azure": "Azure SQL, zone-redundant, with a failover group into the second region", "google": "AlloyDB or Cloud SQL with a standby, and a replica in the second region"}[cloud]
    rows = [["Second region", f"{WAYS[way][1]}. It {WAYS[way][2]}"], ["In front", {"aws": "CloudFront and WAF, then an Application Load Balancer over three zones", "azure": "Front Door with its firewall, then Application Gateway over three zones", "google": "The global load balancer with Cloud Armor and Cloud CDN"}[cloud]]]
    sums = ""
    if f["users"]:
        asks = ceil(f["users"] / 10)
        need = ceil(asks / 200)
        each = max(1, ceil(need / 2))
        sums = f"{f['users']:,} people who click every 10 seconds are {asks:,} requests a second. At 200 for one machine that is {need}, and {each * 3} over three zones, so that one zone may fail."
        rows.append(["Machines", f"{each} in each of three zones, more by themselves at 50% load. The 200 is my guess: measure one first"])
    rows += [["Data", store], ["Work that can wait", "Into a queue, so a rush makes it later and loses nothing"], ["Carts and sign-ins", "In a shared memory, and never on one machine"],
             ["Turned down", f"{WAYS[way + 1][0]} It {WAYS[way + 1][2]}, and you can wait {lasts(back)}" if way < 3 else f"{WAYS[2][0]} It takes some minutes, and you have {lasts(back)}"], ["Way back", "Each new version goes to one in twenty first, and back by itself when errors rise"]]
    hint = "Losing nothing at all works only between zones close to each other. Across regions the last second can be lost." if lose == 0 else f"The second copy is seconds behind, and you allow {lasts(lose)}." if lose < 3600 and way > 1 else f"A copy every {lasts(max(300, lose / 2))} keeps the loss under {lasts(lose)}."
    return {"say": WAYS[way][0], "more": " ".join(filter(None, (f"You want it back within {lasts(back)}." if f["back"] is not None else "You didn’t say how long it may be away, so I took 4 hours.", hint, sums))), "rows": rows,
            "ask": "What does one hour away really cost you? That decides whether the second region pays for itself.", "first": "Switch the first region off on a quiet morning, on purpose, and take the time. A plan that nobody tried isn’t one."}


def accounts(f):
    if not f["accounts"] or f["accounts"] < 3 or not re.search(r"(?i)\baccounts|subscriptions|landing zone", f["text"]) or not re.search(r"(?i)\baws|azure|google|cloud|logging|landing", f["text"]):
        return None
    aws = (f["cloud"] or "aws") == "aws"
    return {"say": "Group them by what they have to obey, and not by department.", "more": "Production, tests, and one group for security. Departments change every year, and rules don’t. The logs go into an account of their own that no department can enter."
            + (" The rules from above don’t bind the main account, so nothing runs in it, and two people hold its keys." if aws else ""),
            "rows": [["Nobody stops the logs", "A service control policy forbids it in every member account" if aws else "A policy on the management group forbids it, with deny"], ["Nobody deletes them", "S3 Object Lock in compliance mode, in the log account. Not even its owner can" if aws else "Storage that can’t be changed, with a locked time to keep"],
                     ["Signing in", "Once, with the company’s own directory, and rights that end by themselves" + (", through IAM Identity Center" if aws else ", through Entra ID")], ["New accounts", "Made by Control Tower, with the rules already in them" if aws else "Made from one template, with the rules already in them"],
                     ["Who pays", "A label for the department on everything, and a report for each"], ["Seen by", "GuardDuty and Security Hub in all, looked at from one account" if aws else "Defender for Cloud and Sentinel over all, looked at from one place"],
                     ["Turned down", "A person who checks each account by hand. With " + f"{f['accounts']} of them that is nobody"], ["Way back", "Each rule goes onto one test account for a week before it goes onto all"]],
            "ask": "Which of them hold data that a law protects? Those get a group of their own.", "first": "List who can stop the logs today. It is mostly more people than anybody thinks."}


def tenants(f):
    if not re.search(r"(?i)multi-?tenan\w+|\btenants?\b|\bsaas\b", f["text"]):
        return None
    own = f["law"] or f["tenants"] and f["tenants"] <= 20
    return {"say": "Give each customer their own database." if own else "One database for all, and the database itself keeps them apart.",
            "more": (f"{'With ' + f['law'] if f['law'] else 'With so few customers'} it’s worth the work: one can be moved, restored or deleted alone." if own else "Each row carries its customer, and a rule in the database lets nobody read another’s row, even when a program forgets to ask. Whoever is large or bound by a law gets their own database.")
            + " Whose data it is comes from the sign-in, and never from what the page sends.", "rows": [["Kept apart by", "A database and a key for each" if own else "Row-level security, with the customer set for each connection"], ["Files", "A folder and a key for each customer, opened by a role that names the customer"],
            ["Too much from one", "A limit for each customer, so that nobody slows the others down"], ["Proved by", "A test at each release that signs in as one customer and tries to read every table of another. One row, and the release stops"], ["Turned down", "One database for all" if own else "A whole copy of everything for each. From about 20 on, nobody can update them all"],
            ["Logs", "Each line names the customer, and no line holds their data"]], "ask": "Does any customer’s contract say where its data has to lie, or that it lies alone?", "first": "Write the test that tries to break in, before the first table."}


def mainframe(f):
    if not re.search(r"(?i)\bcobol\b|mainframe|\bcics\b|\bjcl\b|as/?400|\bz/?os\b", f["text"]):
        return None
    aws = (f["cloud"] or "aws") == "aws"
    return {"say": "Don’t move it whole. Take one piece out at a time.", "more": "First find out what still runs: a year of job logs, with the year’s end in it, mostly shows programs that nobody calls any more. Then copy the data out each night, so that new things can read it. Then replace one area, let both run side by side, and compare every cent.",
            "rows": [["Begin with", "What reads and doesn’t write, such as reports and questions about a balance"], ["Rules in the code", "A model reads the programs and writes the rules down. A person who knows the work confirms each one, and real cases test it"], ["Mind", "Numbers there are packed decimals and letters are EBCDIC. Floating point loses cents"],
                     ["Proved by", "Three month’s ends side by side with no difference"], ["Turned down", "Rewriting all at once. That is the way that fails most, since nobody can test it before the last day"], *([["Makers", "AWS takes no new customers for its own mainframe runtime any more. It points to AWS Transform or to vendors"]] if aws else []), ["Way back", "The old program stays callable until its area went three months without a difference"]],
            "ask": "Who still knows these programs, and until when are they here?", "first": "Sit down with that person this month. That knowledge is the part that can’t be bought."}


def answers(f):
    if not re.search(r"(?i)\b(?:documents?|papers?|files?|pdfs?|manuals?|contracts?|knowledge)\b", f["text"]) or not re.search(r"(?i)\b(?:answers?|questions?|\brag\b|search|chat\w*|ask|find)\b", f["text"]):
        return None
    pieces = f["papers"] and f["papers"] * 5
    room = pieces and pieces * 1024 * 4
    size = f"{f['papers']:,} documents make about {pieces:,} pieces, and {much(room)} for their positions, or {much(room / 4)} pressed. {'One machine holds that' if room < 2.5e11 else 'That takes several machines'}." if pieces else ""
    return {"say": "Check the rights in the search itself, before anything reaches the model.", "more": " ".join(filter(None, ("What somebody may not see is never found, so no trick with words gets it out.", size, "Each answer names its page, and where nothing fits it says so."))),
            "rows": [["Rights", "Taken from where the document lies, at the moment of the question. A copy of them is old by tomorrow"], ["Found by", "Words and meaning together, then the best 50 put in order by a second model, and 5 are read"], ["Cut", "Along headings, with the title in each piece. Tables stay whole"], ["Kept fresh", "Only what changed is read again. What was deleted is gone within the hour"],
                     ["Proved by", "200 real questions with the right page. First whether the page is found, then whether the answer is right"], ["Turned down", "Training a model on the documents. It can’t forget one, and knows nothing of rights"], ["Mind", "Text in a document can hold orders for the model. It gets no tools while it reads"]],
            "ask": "Where do the rights stand today: in the folders, or in people’s heads?", "first": "Collect 50 questions that people really asked last month."}


def agent(f):
    t = f["text"]
    if not re.search(r"(?i)\bagents?\b|\bassistant\b|\bautomat\w+|\bai\b|\bworkflow\b", t) or not re.search(r"(?i)\b(?:writes?|enters?|updates?|books?|posts?|system|crm|erp|records?|checks?)\b", t) or not re.search(r"(?i)\bdesign|architect", t):
        return None
    sure = lambda p: ceil(log(.05) / log(1 - p))  # noqa: E731  So many cases without one mistake say with 95% that fewer than p go wrong.
    return {"say": "Fixed steps with a model in one of them, and not a free agent.", "more": f"The steps are known beforehand. A model reads, because everybody writes differently. Rules check, because they never guess. A person says yes before anything is written, until {sure(.02)} cases in a row went right: that shows with 95% that fewer than 2 in 100 go wrong. For 1 in 100 it takes {sure(.01)}.",
            "rows": [["Reads", "A model" + (" on your own computers, so nothing that " + f["law"] + " protects leaves the house" if f["law"] else ", with the place in the paper for each field")], ["Checks", "Rules in code, each with its number and date. What fits none goes to a person"], ["Writes", "Through one narrow door that can only do this. Each entry carries a number of its own, so that a second try never books twice"],
                     ["When it breaks", "Each step is kept. It goes on where it was, tries three times with longer waits, then asks somebody"], ["Rights", "Its own name in the system, with less than the person who does it today"], ["Seen by", "Each step, its reason, its seconds and its cost, kept for " + ("six years, as is usual under HIPAA" if f["law"] == "HIPAA" else "as long as the entry itself")],
                     ["Turned down", "An agent that decides its own steps. It is slower and dearer, and nobody can test every way it may take"], ["Way back", "Every entry can be taken back for a day, and one switch stops it"]],
            "ask": "How many come in a day, and how many of them does a person correct today? That is the number to beat.", "first": f"Take {sure(.02)} finished cases, let it work on them without writing, and compare."}


def reach(f):
    where = [n for n, w in (("Snowflake", r"snowflake"), ("S3", r"\bs3\b"), ("Oracle", r"\boracle\b"), ("SQL Server", r"sql server"), ("MySQL", r"mysql"), ("PostgreSQL", r"postgres\w*"), ("Databricks", r"databricks"), ("BigQuery", r"bigquery"), ("SAP", r"\bsap\b"), ("Salesforce", r"salesforce")) if re.search(w, f["text"], re.I)]
    if len(where) < 2 or not re.search(r"(?i)\b(?:all of it|spread|across|together|without (?:copying|moving)|one place|every\w*|both)\b", f["text"]):
        return None
    opens = [w for w in where if w == "PostgreSQL"]
    return {"say": "Leave it where it is, and carry the question there.", "more": f"Each of the {len(where)} counts and adds up by itself, and only the sums travel. What is asked every day gets a small copy each night. " + (f"Of these I can open {opens[0]} myself today. " if opens else "None of these can I open by myself yet: today that is PostgreSQL and SQLite. ") + "For the rest I take an export.",
            "rows": [*[[w, {"S3": "Asked with SQL where the files lie, through Athena", "Oracle": "A reading copy, so the real one isn’t slowed down", "SAP": "Its released services, and never its tables directly", "Salesforce": "Its own interface, within the calls it allows a day"}.get(w, "A login that can only read, on views and not on tables")] for w in where],
                     ["One meaning", "A list that says what “customer” is in each, and which number joins them"], ["Rights", "The person’s own, checked at each source. IT decides once, in one place"], ["Turned down", "Copying all into one more warehouse first. It takes a year, and is old on the day it is done"]],
            "ask": "Which three questions does nobody get answered today, because the data lies apart?", "first": "Answer one of those three by hand across all of them. It shows where the numbers don’t match."}


KINDS = (mainframe, reach, accounts, tenants, answers, agent, database, files, app)


def answer(text):
    """The design, or None if it isn't one. The narrow kinds come first, since every one of them is also a system."""
    text = str(text)[:6000]
    if not WANT.search(text) or MADE.search(text):
        return None
    f = read(text)
    for kind in KINDS:
        if d := kind(f):
            assumed = "" if f["cloud"] or kind in (answers, agent, reach, tenants, mainframe) else "You named no cloud, so I took AWS. "
            return {"id": "design", "drawer": None, "asks": [], "say": d["say"], "more": d["more"], "rows": [*d["rows"], ["First step", d["first"]], ["What could change my mind", d["ask"]]],
                    "how": f"{assumed}Worked out from your sentence, without a model. What the makers offer is as of December 2026, so look before you order."}
    return None
