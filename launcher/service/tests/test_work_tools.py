from datetime import date

from service import work_tools
from service.connect import System
from stand_in import system


def issue(key, done=False, owner="Ana", due="2027-03-01", updated="2027-02-10T09:00:00.000+0000", blocked=None):
    state = lambda d: {"name": "Done" if d else "Open", "statusCategory": {"key": "done" if d else "new"}}  # noqa: E731
    links = [{"type": {"inward": "is blocked by"}, "inwardIssue": {"key": k, "fields": {"status": state(d)}}} for k, d in blocked or []]
    return {"key": key, "fields": {"summary": f"About {key}", "status": state(done), "assignee": owner and {"displayName": owner}, "duedate": due, "updated": updated, "issuelinks": links}}


def test_every_page_of_tickets_comes_and_the_worst_stands_first():
    first = {"total": 4, "issues": [issue("A-1", done=True), issue("A-2")]}
    second = {"total": 4, "issues": [issue("A-3", due="2027-02-01", owner=None, blocked=[("A-2", False), ("A-1", True)]), issue("A-4", updated="2027-01-02T09:00:00.000+0000")]}
    with system([(200, {}, first), (200, {}, second)]) as (address, asked):
        found = list(work_tools.tickets(System(address), "project = A"))
    assert "startAt=2" in asked[1][1] and [t.key for t in found] == ["A-1", "A-2", "A-3", "A-4"]
    said = work_tools.report(found, date(2027, 2, 11), date(2027, 3, 10))
    assert (said["done"], said["of"], said["days"]) == (1, 4, 27)
    assert [(f["key"], f["why"]) for f in said["flags"]] == [("A-3", ["10 days late", "waits for A-2", "nobody owns it"]), ("A-4", ["quiet for 40 days"])]


def test_a_page_becomes_plain_text():
    rows = {"results": [{"title": "Plan", "body": {"storage": {"value": "<h1>Launch</h1><p>On 1&nbsp;March &amp; not before.</p><script>steal()</script>"}}}], "_links": {}}
    with system([(200, {}, rows)]) as (address, _):
        (page,) = work_tools.pages(System(address), "space = GTM")
    assert page.paper == "Plan" and page.text == "Launch\nOn 1 March & not before."


def test_only_files_come_from_sharepoint():
    with system(lambda n: (200, {}, {"value": [{"name": "folder", "folder": {}}, {"name": f"{n}.docx", "file": {}}], **({"@odata.nextLink": "/v1.0/next"} if n == 1 else {})})) as (address, _):
        assert [f["name"] for f in work_tools.files(System(address), "gtm")] == ["1.docx", "2.docx"]
