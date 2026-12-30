"""Tickets from Jira, pages from Confluence and files from SharePoint, only read. Jira and Confluence here are the ones that a company runs itself
(Data Center), with a personal access token: System("https://jira.example.com", {"Authorization": "Bearer ..."}).

`report` turns tickets into what a launch meeting needs: what is late, stuck, without an owner or quiet, worst first. Rules decide that and no model,
so the same tickets always give the same report."""

from __future__ import annotations

from datetime import date
from html import unescape
import re
from typing import Any, Dict, Iterable, Iterator, List, NamedTuple, Optional

from .connect import System, at
from .shapes import Page


class Ticket(NamedTuple):
    key: str
    what: str
    state: str
    done: bool
    owner: Optional[str]
    due: Optional[date]
    moved: date
    waits_for: List[str]


def day(text: Any) -> Optional[date]:
    return date.fromisoformat(str(text)[:10]) if text else None


def tickets(jira: System, jql: str, size: int = 100) -> Iterator[Ticket]:
    start = 0
    while True:
        answer = jira.call("GET", "rest/api/2/search", jql=jql, startAt=start, maxResults=size, fields="summary,status,assignee,duedate,updated,issuelinks")
        for issue in answer["issues"]:
            f = issue["fields"]
            blocks = [link["inwardIssue"] for link in f.get("issuelinks") or [] if at(link, "type.inward") == "is blocked by" and link.get("inwardIssue")]
            yield Ticket(issue["key"], f["summary"], f["status"]["name"], at(f, "status.statusCategory.key") == "done", at(f, "assignee.displayName"), day(f.get("duedate")), day(f["updated"]) or date.min, [b["key"] for b in blocks if at(b, "fields.status.statusCategory.key") != "done"])
        start += len(answer["issues"])
        if not answer["issues"] or start >= answer["total"]:
            return


def pages(confluence: System, cql: str) -> Iterator[Page]:
    """Each page as plain text, ready for chunks.cut. The person whose token it is decides what can be seen, so take one that sees no more than your readers."""
    for row in confluence.pages("rest/api/content/search", "results", "_links.next", cql=cql, limit=50, expand="body.storage"):
        text = re.sub(r"(?is)<(?:script|style)\b.*?</(?:script|style)>", " ", at(row, "body.storage.value") or "")
        text = unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?i)</(?:p|h\d|li|tr|div)>|<br\s*/?>", "\n", text)))
        yield Page(paper=row["title"], page=1, text="\n".join(line for raw in text.splitlines() if (line := " ".join(raw.split()))))


def files(graph: System, site: str) -> Iterator[Dict[str, Any]]:
    """What lies in a SharePoint site, over Microsoft Graph: name, address and when it changed."""
    for row in graph.pages(f"v1.0/sites/{site}/drive/root/delta", "value", ("@odata.nextLink",)):
        if "file" in row:
            yield {"name": row["name"], "address": row.get("webUrl"), "changed": row.get("lastModifiedDateTime")}


def report(found: Iterable[Ticket], today: date, launch: date, quiet: int = 7) -> Dict[str, Any]:
    everything = list(found)
    waiting = [t for t in everything if not t.done]
    flags = []
    for t in waiting:
        why = [
            f"{(today - t.due).days} days late" if t.due and t.due < today else "",
            f"due {(t.due - launch).days} days after the launch" if t.due and t.due > launch else "",
            f"waits for {', '.join(t.waits_for)}" if t.waits_for else "",
            "nobody owns it" if not t.owner else "",
            "no date" if not t.due else "",
            f"quiet for {(today - t.moved).days} days" if (today - t.moved).days >= quiet else "",
        ]
        if any(why):
            flags.append((t, [w for w in why if w]))
    flags.sort(key=lambda f: (-len(f[1]), f[0].due or date.max, f[0].key))
    return {"done": len(everything) - len(waiting), "of": len(everything), "days": (launch - today).days, "flags": [{"key": t.key, "what": t.what, "owner": t.owner, "why": why} for t, why in flags]}
