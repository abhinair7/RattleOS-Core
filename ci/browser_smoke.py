"""Click-through release gate against real Chromium and an isolated sample company.

Run after installing the prebuilt tools and proof checker. No real customer data,
model keys or mocked HTTP responses are used. Screenshots are evidence, not proof.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / ".build/evidence/browser"


def replay(page):
    page.goto((ROOT / "examples/gate/index.html").as_uri())
    for limit, price in (("5%", 120), ("10%", 130), ("20%", 142)):
        page.locator("#limit").select_option(label=limit)
        page.get_by_role("button", name="Show the decisions").click()
        expect(page.locator("#result")).to_contain_text(f"The shop confirmed ${price}.")
        expect(page.locator("#calls")).to_contain_text("Stopped")
        page.get_by_text("Inspect rules, decisions and recorded writes").click()
        expect(page.locator("#trace")).to_be_visible()
        page.get_by_role("button", name="Start over").click()
        expect(page.locator("#limit")).to_have_value("10%")


def desktop(page, url):
    page.goto(url)
    page.get_by_role("button", name="Look around first").click(timeout=90_000)
    command = page.get_by_role("combobox")
    expect(command).to_be_visible(timeout=60_000)
    page.get_by_text("Draft by voice or keyboard").click()
    page.get_by_label("Work notes", exact=True).fill("Review tickets\nwith missing receipts.")
    page.get_by_role("button", name="Add to command").click()
    expect(command).to_have_value("Review tickets with missing receipts.")
    command.fill("")
    page.get_by_text("Draft by voice or keyboard").click()
    expect(page.get_by_label("Work notes", exact=True)).to_have_value("")
    page.get_by_text("Draft by voice or keyboard").click()
    expect(page.locator(".home-pilot")).to_contain_text("customer service")
    page.get_by_text("Compare free, local and paid inference").click()
    expect(page.locator(".home-pilot")).to_contain_text("$3.60 / month")
    page.get_by_label("Cases per month").fill("2000")
    expect(page.locator(".home-pilot")).to_contain_text("$7.20 / month")
    page.screenshot(path=str(EVIDENCE / "workspace-wide.png"))
    page.get_by_text("Compare free, local and paid inference").click()
    # Seed a private synthetic source through the authenticated API; the actual
    # lookup, selection, question and evaluation below are real UI clicks.
    page.evaluate("""async () => {
      const headers = {'X-Token': sessionStorage.getItem('token')};
      const uploaded = await fetch('/api/desk/documents', {method: 'POST',
        headers: {...headers, 'X-Name': 'Pilot test handbook.txt'},
        body: 'Refund requests need a receipt. Clearance items are excluded.'});
      if (!uploaded.ok) throw Error(await uploaded.text());
      const {added} = await uploaded.json();
      const authorized = await fetch('/api/desk/document', {method: 'POST', headers,
        body: JSON.stringify({id: added, apps: ['agents'], stays: true})});
      if (!authorized.ok) throw Error(await authorized.text());
    }""")
    page.get_by_text("Test knowledge readiness before deployment").click()
    page.get_by_role("button", name="Choose approved documents").click()
    page.get_by_label("Pilot test handbook.txt").check()
    page.get_by_text("Try a typed customer question").click()
    page.get_by_label("Customer question").fill("Refund requests?")
    page.get_by_role("button", name="Find supporting evidence").click()
    expect(page.locator(".pilot-eval")).to_contain_text("One supporting passage found")
    evidence = page.locator(".pilot-eval")
    expect(evidence).not_to_contain_text("Clearance items are excluded.")
    evidence.get_by_role("button", name="Read nearby text").click()
    expect(evidence).to_contain_text("Clearance items are excluded.")
    evidence.get_by_role("button", name="Show only the match").click()
    expect(evidence.get_by_role("button", name="Read nearby text")).to_be_visible()
    expect(evidence).not_to_contain_text("Clearance items are excluded.")
    evidence.get_by_text("Check proposed replies").click()
    drafts = evidence.get_by_label("Drafts to compare")
    drafts.fill("Refund requests need a receipt.\nRefund requests do not need a receipt.")
    evidence.get_by_role("button", name="Find supporting evidence").click()
    expect(evidence).to_contain_text("Drafts differ")
    expect(evidence).to_contain_text("Draft 2 has no exact match")
    drafts.fill("Refund requests need a receipt.")
    expect(evidence).not_to_contain_text("Drafts differ")
    evidence.get_by_role("button", name="Find supporting evidence").click()
    expect(evidence).to_contain_text("Exact quote found")
    page.get_by_label("Question", exact=True).fill("Refund requests?")
    page.get_by_label("Expected evidence").fill("need a receipt")
    page.get_by_label("Expected source").select_option(label="Pilot test handbook.txt")
    page.get_by_role("button", name="Run local evaluation").click()
    expect(page.locator(".pilot-eval")).to_contain_text("Supported extractive answers: 1/1")
    page.screenshot(path=str(EVIDENCE / "knowledge-readiness.png"))
    page.get_by_text("Test knowledge readiness before deployment").click()
    page.set_viewport_size({"width": 820, "height": 720})
    expect(command).to_be_visible()
    page.screenshot(path=str(EVIDENCE / "workspace-narrow.png"))

    # Outcome shortcuts are visible without opening engineering settings.
    page.get_by_role("button", name="Monthly findings from emails", exact=True).click()
    mail = page.locator('.win[aria-label="Monthly email findings"]')
    expect(mail).to_be_visible()
    mail.get_by_label("Or paste CSV").fill("sender,date,subject,body\na@example.com,2026-12-01,Update,Checked stock\nb@example.com,2026-12-02,Private,Other sender")
    mail.get_by_role("button", name="Find senders").click()
    mail.get_by_label("a@example.com").check()
    mail.get_by_label("Reporting month").fill("2026-12")
    mail.get_by_role("button", name="Create consolidated report").click()
    report = mail.locator("[aria-live=polite]")
    expect(report).to_contain_text("Consolidated findings — 2026-12")
    expect(report).to_contain_text("Checked stock")
    expect(report).not_to_contain_text("Other sender")
    page.screenshot(path=str(EVIDENCE / "monthly-findings.png"))
    mail.get_by_role("button", name="Close", exact=True).click()
    page.get_by_role("button", name="Build an MCP tool", exact=True).click()
    mcp = page.locator('.win[aria-label="Build an MCP"]')
    mcp.get_by_role("button", name="Build and test").click()
    expect(mcp).to_contain_text("Local protocol checks passed")
    expect(mcp).to_contain_text("Reject unknown tool")
    mcp.get_by_label("Source format").select_option("openbb-daily")
    expect(mcp).not_to_contain_text("Local protocol checks passed")
    mcp.get_by_role("button", name="Build and test").click()
    expect(mcp).to_contain_text("DEMO · USD")
    expect(mcp).to_contain_text("2 daily observations")
    mcp.get_by_text("Review normalized prices").click()
    expect(mcp.get_by_text("920", exact=True)).to_be_visible()
    mcp.get_by_label("Source format").select_option("json")
    expect(mcp.get_by_label("Tool name")).to_have_value("get_shipping_policy")
    expect(mcp).not_to_contain_text("DEMO · USD")
    mcp.get_by_role("button", name="Close", exact=True).click()

    # Compare local meter readings without mixing units or retaining a stale verdict.
    command.fill("Meter readings")
    page.get_by_role("option", name=re.compile("Meter readings")).click()
    compute = page.locator('.win[aria-label="Compute"]')
    compute.get_by_label("Opening reading (kWh)").fill("47235")
    compute.get_by_label("Closing reading (kWh)").fill("48310")
    compute.get_by_label("Elapsed hours").fill("100")
    compute.get_by_label("Optional limit (kWh)").fill("1000")
    compute.get_by_role("button", name="Check usage").click()
    status = compute.get_by_role("status")
    expect(status).to_contain_text("1,075 kWh used")
    expect(status).to_contain_text("75 kWh over the limit")
    expect(status).to_contain_text("10.75 kW")
    page.screenshot(path=str(EVIDENCE / "meter-readings.png"))
    compute.get_by_label("Closing reading (kWh)").fill("42")
    expect(status).to_be_empty()
    compute.get_by_role("button", name="Check usage").click()
    expect(status).to_contain_text("lower")
    compute.get_by_label("Meter type").select_option("water")
    expect(compute.get_by_label("Opening reading (L)")).to_have_value("")
    expect(status).to_be_empty()
    compute.get_by_label("Opening reading (L)").fill("8.9")
    compute.get_by_label("Closing reading (L)").fill("10.1")
    compute.get_by_label("Elapsed hours").fill("2")
    compute.get_by_role("button", name="Check usage").click()
    expect(status).to_contain_text("0.6 L/h")
    compute.locator('button[aria-label="Close"]').click()
    expect(compute).not_to_be_visible()

    page.evaluate("""async () => {
      const headers = {'X-Token': sessionStorage.getItem('token')};
      const uploaded = await fetch('/api/desk/documents', {method: 'POST',
        headers: {...headers, 'X-Name': 'Private sample.txt'}, body: 'Synthetic restricted example.'});
      if (!uploaded.ok) throw Error(await uploaded.text());
      const {added} = await uploaded.json();
      const restricted = await fetch('/api/desk/document', {method: 'POST', headers,
        body: JSON.stringify({id: added, apps: [], stays: true})});
      if (!restricted.ok) throw Error(await restricted.text());
    }""")
    # A previous grant must not select that file for future agents.
    command.fill("Agents")
    page.get_by_role("option", name=re.compile("^Agents")).click()
    agents = page.locator('.win[aria-label="Agents"]')
    template = agents.get_by_role("button", name="Answer questions from documents")
    template.click()
    handbook = agents.get_by_role("checkbox", name="Pilot test handbook.txt")
    expect(handbook).not_to_be_checked()
    expect(agents).to_contain_text("No documents selected.")
    expect(agents.get_by_role("button", name="Review access for Private sample.txt")).to_be_visible()
    expect(agents.get_by_role("checkbox", name="Private sample.txt")).to_have_count(0)
    handbook.check()
    expect(agents).to_contain_text("1 document selected for this task.")
    agents.get_by_role("button", name="New agent", exact=True).click()
    template.click()
    expect(handbook).not_to_be_checked()
    agents.locator('button[aria-label="Close"]').click()

    def customers():
        # Read back through the real authenticated local API after each UI decision.
        # Never export the key or include it in a screenshot/log.
        return page.evaluate("""async () => {
          const r = await fetch('/api/desk', {headers: {'X-Token': sessionStorage.getItem('token')}});
          if (!r.ok) throw Error('Readback failed: ' + r.status);
          return (await r.json()).customers.map(c => c.name);
        }""")

    original = customers()
    command.fill("add a customer called Browser Test Harbor")
    page.get_by_role("button", name="Ask or prepare action").click()
    expect(page.get_by_role("button", name="Yes, do it")).to_be_visible()
    assert customers() == original, "A prepared change must not write"
    page.get_by_role("button", name="No", exact=True).click()
    expect(page.locator(".turns")).to_contain_text("Nothing was changed.")
    assert customers() == original
    command.fill("add a customer called Browser Test Harbor")
    page.get_by_role("button", name="Ask or prepare action").click()
    expect(page.get_by_role("button", name="Yes, do it")).to_be_visible()
    page.get_by_role("button", name="Yes, do it").click()
    expect(page.get_by_role("button", name="Undo")).to_be_visible()
    assert customers().count("Browser Test Harbor") == 1
    page.screenshot(path=str(EVIDENCE / "approval.png"))


def correct_answer(page, home):
    """Replay a saved synthetic trial. Use the live desk for edits and rechecks."""
    sys.path.insert(0, str(ROOT))
    from launcher.tune import Tune, write

    trial = Tune(Path(home) / "company", None)
    questions = trial.keep([dict(ask="Refund window?", answers=["30 days"], checked=True)] +
                           [dict(ask=f"Stock for part {i}?", answers=[str(i)], checked=True) for i in range(1, 40)])["questions"]
    start = dict(model=0, way="words", count=2, size=400, rerank=False, temperature=0)
    score = dict(right=15, of=16, low=.71, high=.99, seconds=1, tokens=12)
    miss = dict(question=questions[0]["ask"], cause="unknown", answer="14 days")
    result = dict(verdict="better", start=start, best=dict(start, count=4), new=score, now=dict(score, right=8),
                  causes=[miss], chose=24, kept=16, seed=1, possible=8, tried=4, answers=96, seconds=96,
                  p=.016, low=.1, high=.7, won=7, lost=0, pace=dict(times=1, p=1))
    write(trial.home / "result.json", dict(id="fixture", models=["Fixture"], result=result,
                                          checked_version=trial.checked_version(questions)))
    page.get_by_role("combobox").fill("Best setup")
    page.get_by_role("option", name=re.compile("^Best setup")).click()
    setup = page.locator('.win[aria-label="Best setup"]')
    use = setup.get_by_role("button", name="Use this setup")
    expect(use).to_be_visible()
    setup.locator(".causes summary").click()
    setup.get_by_role("button", name="Review expected answer").click()
    answer = setup.get_by_label("What a right answer holds").first
    expect(answer).to_be_focused()
    expect(answer).to_have_value("30 days")
    answer.fill("14 days")
    setup.get_by_role("tab", name="Test", exact=True).click()
    expect(setup).to_contain_text("Save your corrections first")
    setup.get_by_role("button", name="Go to questions").click()
    save = setup.get_by_role("button", name="Save", exact=True)
    save.click()
    expect(save).to_be_disabled()
    setup.get_by_role("tab", name="Result", exact=True).click()
    expect(setup).to_contain_text("These results are historical")
    expect(use).to_have_count(0)
    assert trial.questions()[0]["answers"] == ["14 days"]


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rattle-browser-") as home, sync_playwright() as pw:
        # --no-open returns the browser link without invoking the OS browser.
        cmd = [sys.executable, "-m", "launcher", "--host-projection", "--home", home, "--no-open"]
        log = Path(home) / "launcher.log"
        with log.open("w+") as err:
            child = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True)
            try:
                line = child.stdout.readline()
                link = re.search(r"http://127\.0\.0\.1:\d+/#\S+", line)
                if not link:
                    raise RuntimeError("Local launcher did not provide a browser link")
                browser = pw.chromium.launch()
                try:
                    context = browser.new_context(viewport={"width": 1440, "height": 960}, reduced_motion="reduce",
                                                  locale="en-US")
                    page = context.new_page()
                    page.set_default_timeout(30_000)
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    replay(page)
                    desktop(page, link.group())
                    correct_answer(page, home)
                    assert not errors, errors
                    print("Browser replay, sample setup, inference, knowledge readiness, typed assistance, decline, approval and readback passed.")
                finally:
                    browser.close()
            finally:
                child.terminate()
                try:
                    child.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                child.stdout.close()
                child.stdin.close()


if __name__ == "__main__":
    main()
