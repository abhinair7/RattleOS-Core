"""Read sections within a single visible document. Pages, offsets and paths stay attached."""
from collections import defaultdict, deque
import re


def headings(db, document, visible):
    if document not in visible:
        return []
    rows = db.execute("""SELECT p.id,p.page,p.start,p.heading,substr(s.text,p.start+1,p.end-p.start)
        FROM passages p JOIN pages s ON s.document=p.document AND s.page=p.page
        WHERE p.document=? ORDER BY p.page,p.start""", (document,))
    stack, entries = [], []
    for ident, page, start, heading, body in rows:
        title = heading.lstrip("# ").strip()
        if not title or not (body == heading or body.startswith(heading + "\n") or body.startswith(heading + "\r")):
            if not entries:
                entries.append(dict(passage=ident, page=page, path=["Start"], level=1))
            continue
        number = re.match(r"^(\d+(?:\.\d+)*)[.)]?\s+", title)
        level = len(heading) - len(heading.lstrip("#")) or (1 + number[1].count(".") if number else 1)
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        entries.append(dict(passage=ident, page=page, path=[s[1] for s in stack], level=level))
    return entries


def section(db, document, ident, visible):
    """Read a subtree plus explicit section links. Ambiguous and missing links stay unresolved."""
    toc = headings(db, document, visible)
    if not toc:
        raise ValueError("No such section.")
    entries, names = {}, defaultdict(list)
    for i, row in enumerate(toc):
        entries[row["passage"]] = i
        name = row["path"][-1].casefold().rstrip(":")
        number = re.match(r"^(\d+(?:\.\d+)*)[.)]?\s+", name)
        if number:
            names[number[1]].append(i)
            name = name[number.end():]
        names[name].append(i)
    rows = db.execute("""SELECT p.id,p.page,substr(s.text,p.start+1,p.end-p.start)
        FROM passages p JOIN pages s ON s.document=p.document AND s.page=p.page
        WHERE p.document=? ORDER BY p.page,p.start""", (document,))
    parts = defaultdict(list)
    start = None
    for pid, page, text in rows:
        if pid in entries:
            current = entries[pid]
        if pid == ident:
            start = current
        parts[current].append(dict(passage=pid, page=page, text=text))
    if start is None:
        raise ValueError("No such section.")
    todo, seen, out, unresolved = deque([start]), set(), [], set()
    link = re.compile(r"\bsection\s+(\d+(?:\.\d+)*)\b|§\s*(\d+(?:\.\d+)*)\b|\b(definitions|exclusions)\b", re.I)
    while todo:
        first = todo.popleft()
        for i in range(first, len(toc)):
            if i != first and toc[i]["level"] <= toc[first]["level"]:
                break
            if i in seen:
                continue
            seen.add(i)
            out.append(dict(path=toc[i]["path"], parts=parts[i]))
            for part in parts[i]:
                for match in link.finditer(part["text"]):
                    key = next(g for g in match.groups() if g).casefold()
                    if len(names[key]) != 1:
                        unresolved.add(key)
                    elif names[key][0] not in seen:
                        todo.append(names[key][0])
    return {"sections": out, "unresolved": sorted(unresolved)}
