"""Build the self-contained browser workbench from an explicit allowlist."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from infra.export_guard import archive_entry  # noqa: E402
from ci.portable import DemoArchive  # noqa: E402

SOURCE = ROOT / "examples/decision"
NAME = "Rattle-Shift"


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    html = (SOURCE / "shift.html").read_text(encoding="utf-8")
    raw = (SOURCE / "ledger.csv").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "76eec384f277003ab418fcbfd17c484c787053a53ed0093705ea215adeb1840f":
        raise ValueError("Package only the reviewed fictional ledger.")
    sample = raw.decode("utf-8")
    scripts = "\n".join((SOURCE / name).read_text(encoding="utf-8") for name in ("engine.js", "records.js", "shift.js"))
    if "<" in sample or "</script" in scripts.lower():
        raise ValueError("Unsafe embedded data.")
    page = out / (NAME + ".html")
    page.write_text(html.replace("REPLACE_SAMPLE", sample).replace("/* LOCAL_CODE */", scripts), encoding="utf-8")
    path = out / (NAME + ".zip")
    with DemoArchive(path, "w") as archive:
        for key, file in [(page.name, page), ("ledger.csv", SOURCE / "ledger.csv"), ("README.md", SOURCE / "README.md"), ("LICENSE", ROOT / "LICENSE")]:
            archive_entry(archive, file.parent, key, file)
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() or archive.read("RattleOS-Core/" + page.name) != page.read_bytes():
            raise RuntimeError("Invalid offline download.")
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    (out / (path.name + ".sha256")).write_text(f"{checksum}  {path.name}\n")
    print(path.name, checksum, flush=True)
    return path


def clicks():
    from playwright.sync_api import expect, sync_playwright
    evidence = ROOT / ".build/evidence/browser"
    evidence.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as pw:
        root = Path(scratch)
        with zipfile.ZipFile(build(root)) as package:
            package.extractall(root)
        folder = root / "RattleOS-Core"
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 960})
        page.set_default_timeout(7000)
        errors, requests = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: requests.append(req.url) if req.url.startswith(("http:", "https:")) else None)
        page.goto((folder / "Rattle-Shift.html").as_uri())
        expect(page.locator("#headline")).to_contain_text("21 units short")
        expect(page.locator("#value")).to_contain_text("$3,780")
        page.screenshot(path=str(evidence / "shift.png"), full_page=True)
        page.get_by_text("Would the extra shift capacity pay off?").click()
        page.get_by_label("Extra cost per unit").fill("100")
        page.get_by_label("One-time shift cost").fill("2000")
        expect(page.locator("#payoff")).to_contain_text("-$320")
        page.get_by_role("button", name="Simulate 10.5 more kWh").click()
        expect(page.locator("#headline")).to_contain_text("covers 217")
        page.get_by_text("Undo simulation").click()
        page.locator("#scenario").select_option("book")
        page.get_by_label("Confirmed units").fill("300")
        expect(page.locator("#headline")).to_contain_text("104 units short")
        page.get_by_text("How did the models compete?").click()
        expect(page.locator("#methods")).to_contain_text("Ridge regression")
        raw = (folder / "ledger.csv").read_bytes()
        def upload(content):
            with page.expect_file_chooser() as picker:
                page.get_by_text("Use my CSV").click()
            picker.value.set_files({"name": "test.csv", "mimeType": "text/csv", "buffer": content})
        upload(raw.replace(b"8,CASE,12,180.00", b"5,CASE,12,180.00"))
        expect(page.locator("#origin")).to_contain_text("Local CSV")
        expect(page.locator("#headline")).to_contain_text("57 units short")
        with page.expect_download() as download:
            page.get_by_text("Save decision and evidence").click()
        check = json.loads(download.value.path().read_text())
        assert check["gap"] == 57 and check["potentialSalesCents"] == 1026000 and check["reviewRequired"]
        upload(b"date,stock\n2026-01-01,0")
        expect(page.locator("#alert")).to_contain_text("headings")
        expect(page.locator("#workspace")).to_be_hidden()
        page.get_by_text("Reset example").click()
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator("#headline")).to_contain_text("21 units short")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(evidence / "shift-phone.png"), full_page=True)
        assert not errors and not requests, (errors, requests)
        browser.close()
    print("Shift, changed ledger, malformed records, export, mobile and offline checks passed.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--clicks"]:
        clicks()
    else:
        build(ROOT / "dist")
