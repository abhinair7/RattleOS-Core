"""Services that let Mellobell in at their own page: one click, their sign-in, done. No key to look for, and no password that Mellobell sees.

Each of these takes a program on by itself (RFC 7591), which was looked up on December 30, 2026. A service that only lets programs in that its maker has
registered there, such as Gmail, Outlook or Slack, isn't in the list, because a button that ends in an error helps nobody.
"""

import re
import threading
import time
from urllib.parse import urlsplit
import webbrowser

from infra import vault

from . import entry

ALL = [dict(zip(("id", "name", "about", "target", "work"), s)) for s in (
    ("notion", "Notion", "Notes and pages", "https://mcp.notion.com/mcp", r"manag|director|founder|ceo|product|hr|people|market|sales|service"),
    ("atlassian", "Jira and Confluence", "Tickets and pages", "https://mcp.atlassian.com/v1/mcp", r"engineer|software|develop|cloud|it\b|product|project|service"),
    ("linear", "Linear", "Issues and projects", "https://mcp.linear.app/mcp", r"software|develop|product"),
    ("sentry", "Sentry", "Errors in your software", "https://mcp.sentry.dev/mcp", r"software|develop|cloud|it\b"),
    ("vercel", "Vercel", "Websites and their releases", "https://mcp.vercel.com", r"software|develop|web"),
    ("supabase", "Supabase", "Databases", "https://mcp.supabase.com/mcp", r"software|develop|data"),
    ("stripe", "Stripe", "Payments and invoices", "https://mcp.stripe.com", r"financ|account|controller|cfo|founder|sales"),
    ("paypal", "PayPal", "Payments and invoices", "https://mcp.paypal.com/mcp", r"financ|account|controller|cfo|shop"),
    ("square", "Square", "Sales, stock and customers", "https://mcp.squareup.com/mcp", r"financ|shop|store|restaurant|cafe|salon"),
    ("intercom", "Intercom", "What customers write", "https://mcp.intercom.com/mcp", r"service|support|customer|success"),
    ("monday", "monday.com", "Boards and tasks", "https://mcp.monday.com/mcp", r"manag|project|operations|supply|purchas|buyer|market"),
    ("clickup", "ClickUp", "Tasks and documents", "https://mcp.clickup.com/mcp", r"manag|project|operations|market"),
    ("airtable", "Airtable", "Tables", "https://mcp.airtable.com/mcp", r"operations|supply|purchas|buyer|data|market"),
    ("canva", "Canva", "Designs", "https://mcp.canva.com/mcp", r"market|design|sales"),
)]
CLOSED = {"gmail": "Google", "google calendar": "Google", "google drive": "Google", "outlook": "Microsoft", "teams": "Microsoft", "slack": "Slack", "hubspot": "HubSpot", "asana": "Asana", "box": "Box", "altium": "Altium", "xero": "Xero"}
ASKED = re.compile(r"(?i)^(?:please )?(?:connect|sign (?:me )?in (?:to|with)|log (?:me )?in (?:to|with)|link|hook up)(?: (?:me )?(?:to|with))? (?:my |our |the )?(?P<what>[\w. ]{2,40}?)(?: account)?[.!]?$")


def asked(text):
    """"Connect Notion", said in one sentence."""
    if not (m := ASKED.match(" ".join(str(text).split()))):
        return None
    what, base = m["what"].casefold(), {"id": "service", "drawer": None, "rows": [], "how": "", "asks": []}
    if one := next((s for s in ALL if what in (s["id"], s["name"].casefold(), *s["name"].casefold().split(" and "))), None):
        return {**base, "say": f"{one['name']} opens its own sign-in page.", "more": f"You sign in there, and I never see your password. After that I can read what you may read in {one['name']}. I ask before I change anything.",
                "act": {"label": f"Sign in to {one['name']}", "path": "/api/desk/services", "body": {"do": "start", "id": one["id"]}}}
    if maker := CLOSED.get(what):
        return {**base, "say": f"I can’t sign in to {m['what']} yet.", "more": f"{maker} only lets programs in that are registered there, and I’m not registered yet."}
    return None


class Services:
    def __init__(self, links):
        self.links, self.now, self.lock, self.quit, self.shut, self.show = links, None, threading.Lock(), threading.Event(), threading.Event(), webbrowser.open

    def held(self):
        """The connections that somebody signed in to, by the address of the service."""
        return {c["target"]: c for c in self.links.load()["connections"] if c["kind"] == "remote"}

    def view(self):
        held = self.held()
        return {"services": [{k: s[k] for k in ("id", "name", "about")} | {"state": held[s["target"]]["state"] if s["target"] in held else "out"} for s in ALL], "now": self.now}

    def do(self, body):
        what = body.get("do", "view")
        if what == "start":
            one = next((s for s in ALL if s["id"] == body.get("id")), None)
            if not one:
                raise ValueError("I don’t know this service.")
            self.links.stays()  # Nothing is opened while nothing may leave this computer.
            with self.lock:
                self.quit.set()  # Whoever starts another one has given up on the one before.
                self.quit, self.now = threading.Event(), {"id": one["id"], "name": one["name"], "state": "open", "say": f"{one['name']}’s page is open in your browser. Sign in there."}
                threading.Thread(target=self.run, args=(one, self.now, self.quit), daemon=True).start()
        elif what == "stop":
            self.quit.set()
        elif what != "view":
            raise ValueError("Unknown action")
        return self.view()

    def run(self, one, now, quit_):
        try:
            got = entry.sign_in(one["target"], self.show, stop=quit_)
            now.update(state="look", say=f"You’re in. I’m looking at what {one['name']} offers.")
            old = self.held().get(one["target"])
            ident = self.links.save({**({"id": old["id"]} if old else {"kind": "remote", "name": one["name"]}), "target": one["target"], **({"key": got[1]["access"], "days": 90} if got else {})})["id"]
            if got:
                self.links.signed(ident, *got)
            if job := self.links.checking.get(ident):
                job.join(90)
            c = self.links.one(self.links.load(), ident)
            if c["state"] != "ready":
                raise ValueError(c["said"] or f"{one['name']} let you in, but doesn’t answer.")
            # The owner signed in for this. What only reads may run, as the service itself marks it. All else waits for a yes each time.
            self.links.allow({"id": ident, "app": "assistant", "on": True, "consent": True, "tools": {n: "allow" for n, t in c["tools"].items() if t["reads"] and not t.get("changed")}})
            now.update(state="in", say=f"I can read {one['name']} now.")
        except (OSError, ValueError, KeyError) as error:
            now.update(state="failed", say=str(error) if isinstance(error, (ValueError, OSError)) and str(error) else "That didn’t work. Try it once more.")

    def renew(self):
        """New passes before the old ones end, so that nobody has to sign in every hour."""
        for c in self.held().values():
            at = c.get("signin") or {}
            if not at.get("again") or not at.get("ends") or at["ends"] - time.time() > entry.EARLY or c.get("until", 0) < time.time():
                continue
            try:
                if got := entry.renew(at, vault.get(at["again"])):
                    vault.put(c["secrets"]["RATTLEOS_KEY"], got["access"])
                    self.links.signed(c["id"], {k: at[k] for k in ("token", "client", "resource")}, got)
            except (OSError, ValueError) as error:
                with self.links.lock:
                    held = self.links.load()
                    self.links.one(held, c["id"]).update(state="failed", said=str(error))
                    self.links.write(held)

    def keep(self):
        while not self.shut.wait(60):
            try:
                self.renew()
            except (OSError, ValueError):
                pass  # The connections can't be read just now. Their own page says so.

    def close(self):
        self.quit.set()
        self.shut.set()
