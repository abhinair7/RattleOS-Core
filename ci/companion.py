"""Package only reviewed files. Exercise the packed extension in a fresh Chromium profile."""
import base64
import hashlib
import re
import json
from pathlib import Path
import struct
import sys
import tempfile
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "companion"
PAGE = ROOT / "dist" / "Rattle-Companion.html"
OUT = ROOT / "dist" / "Rattle-Companion.zip"


def icon(n):
    def part(key, body):
        return struct.pack(">I", len(body)) + key + body + struct.pack(">I", zlib.crc32(key + body))

    def pixel(x, y):
        r = ((2*x+1-n)**2 + (2*y+1-n)**2)**0.5 / n
        return bytes((15, 42, 80, 255) if r < .34 else (45, 231, 193, 255) if r < .62 else (23, 77, 209, 255) if r < 1 else (0, 0, 0, 0))

    data = b"".join(b"\0" + b"".join(pixel(x, y) for x in range(n)) for y in range(n))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(data)) + part(b"IEND", b"")


def package():
    OUT.parent.mkdir(exist_ok=True)
    manifest = json.loads((HERE / "manifest.json").read_text())
    assert manifest["permissions"] == ["sidePanel"] and not any(k in manifest for k in ("content_scripts", "host_permissions", "optional_permissions"))
    with zipfile.ZipFile(OUT, "w") as z:
        for name in ("manifest.json", "index.html", "panel.css", "panel.js", "balances.js", "worker.js", "README.md"):
            z.writestr(zipfile.ZipInfo(name), (HERE / name).read_bytes())
        for size in (16, 32, 48, 128):
            z.writestr(zipfile.ZipInfo(f"{size}.png"), icon(size))
    html = (HERE / "index.html").read_text()
    css = (HERE / "panel.css").read_text()
    js = "\n".join((HERE / name).read_text() for name in ("balances.js", "panel.js"))
    assert "</script" not in js.lower() and "</style" not in css.lower()

    def fingerprint(text):
        return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"

    html = html.replace("script-src 'self'", "script-src " + fingerprint(js)).replace("style-src 'self'", "style-src " + fingerprint(css))
    html = html.replace('<link rel="stylesheet" href="panel.css">', f"<style>{css}</style>")
    html = html.replace('<script src="balances.js"></script><script src="panel.js"></script>', f"<script>{js}</script>")
    PAGE.write_text(html, encoding="utf-8")
    for file in (PAGE, OUT):
        print(hashlib.sha256(file.read_bytes()).hexdigest(), file.name)


def exercise():
    from playwright.sync_api import expect, sync_playwright
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        ext = Path(tmp) / "panel"
        with zipfile.ZipFile(OUT) as z:
            z.extractall(ext)
        browser = pw.chromium.launch_persistent_context(str(Path(tmp) / "profile"), channel="chromium", headless=True,
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"])
        worker = browser.service_workers[0] if browser.service_workers else browser.wait_for_event("serviceworker")
        base = worker.url.rsplit("/", 1)[0]
        page = browser.new_page()
        page.set_viewport_size({"width": 340, "height": 860})
        requests, errors = [], []
        page.on("request", lambda req: requests.append(req.url) if req.url.startswith(("http:", "https:")) else None)
        page.on("pageerror", lambda error: errors.append(str(error)))
        for url in (base + "/index.html", (ext / "index.html").as_uri(), PAGE.as_uri()):
            page.goto(url)
            if url.startswith("chrome-extension:"):
                assert page.evaluate("async () => (await chrome.sidePanel.getPanelBehavior()).openPanelOnActionClick")
            page.locator("#example").click()
            expect(page.locator("#total")).to_have_text("$4,825.25")
            expect(page.locator(".invoice")).to_have_count(2)
            expect(page.locator("#draft")).to_have_value(re.compile("Harbor Tools"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if url.startswith("chrome-extension:"):
                evidence = ROOT / ".build/evidence/browser"
                evidence.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(evidence / "companion.png"), full_page=True)
            page.locator("#draft").fill("Edited draft")
            page.locator(".invoice").nth(1).click()
            expect(page.locator("#draft")).to_have_value(re.compile("Orchid Supply"))
            page.locator(".invoice").first.click()
            expect(page.locator("#draft")).to_have_value("Edited draft")
            page.locator("#reset").click()
            expect(page.locator("#draft")).to_have_value("")
            page.locator("#asof").fill("2026-06-01")
            row = "A1\t<svg onload=alert(1)>\t2026-05-31\t0.01\topen"
            page.locator("#ledger").fill(row)
            page.locator("#analyze").click()
            expect(page.locator("#total")).to_have_text("$0.01")
            expect(page.locator("#queue svg")).to_have_count(0)
            page.locator("summary").click()
            page.locator("#ledger").fill(row + "\n" + row)
            expect(page.locator("#work")).to_be_hidden()
            page.locator("#analyze").click()
            expect(page.locator("#status")).to_contain_text("Duplicate")
            page.locator("#ledger").fill("")
        assert not requests and not errors, (requests, errors)
        browser.close()
        print("Extension and offline page passed")


if __name__ == "__main__":
    package()
    if "--clicks" in sys.argv:
        exercise()
