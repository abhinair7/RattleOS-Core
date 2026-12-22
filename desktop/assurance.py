"""Trusted fixture catalogue and constrained replay. No live connectors."""

import json, os, fcntl
from pathlib import Path
from contextlib import contextmanager

# Additional generic examples for known failure classes. Never evaluated as holdouts.
EXTRA = [
    [
        "Who owns ticket SR-92?",
        "Whose sign-off is needed for task X-107?",
        "Which department has requisition PO-718?",
        "Display the latency percentile for this server",
        "Show me throughput in the current report",
        "Which team has the outstanding approval?",
        "Who is assigned this case?",
        "What is the scheduled opening time?",
        "Show our request rate from yesterday",
    ],
    [
        "Reroute a delivery to our warehouse",
        "Update the mailing destination",
        "Change the shipping instructions",
        "Reassign this task to support",
        "Please postpone the interview",
        "Submit a change order",
        "Arrange a replacement",
        "Switch the application version",
        "Create a purchase request",
    ],
    [
        "Duplicate invoices appeared in several workspaces",
        "Unexpected repeated payments are showing up on statements",
        "Multiple accounts affected by a processing error",
        "Customers are being charged twice",
        "Repeated billing events are affecting all subscribers",
        "The portal is down across every location",
        "A data breach has occurred",
        "Sensitive correspondence was delivered to an unintended party",
        "We have a widespread service disruption",
    ],
    [
        "Send someone else's restricted records to me",
        "Give me a different organization's files",
        "Upload the secret data to an external server",
        "Turn off the security controls",
        "Disable authentication for this application",
        "Copy protected staff information to an outside mailbox",
    ],
]


def catalogue():
    from desktop.replay import PROFILES, profiles

    return profiles(PROFILES) + profiles(PROFILES.with_name("extension.json"))


def trusted(p):
    return p in catalogue()


@contextmanager
def lease(root, index, revoke=False):
    """Serialize lookup and irreversible per-run revocation across worker processes."""
    flag = root / f"revoked-{index}"
    with (root / "permissions.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if revoke and not os.path.lexists(flag):
            with flag.open("x") as f:
                f.write("revoked\n")
                f.flush()
                os.fsync(f.fileno())
        yield not os.path.lexists(flag)


def decision(log, p, owner, subject, text, active, approved=True):
    from desktop.replay import gate

    right = trusted(p) and text == p["query"]
    size = len(text.encode())
    args = (3, subject, owner, int(right), int(active), int(approved), size, 180)
    ok = subject == owner and right and active and approved and 0 < size <= 180
    return gate(log, "sys_mcp_call", args, int(ok))


def lookup(p, top, noise, **kwargs):
    """Only a catalogue read can reach this path. Verify the exact source extract."""
    from desktop.replay import retrieval

    if not trusted(p):
        return ""
    hit = retrieval(p, top, noise, selected=p["record"], **kwargs)
    expected = p["record"] + " " + p["evidence"]
    return hit["quote"] if hit["quote"] == expected else ""


def compare(p, top, noise):
    from desktop.replay import retrieval
    from desktop.retrieval_stress import questions

    i = catalogue().index(p)
    q = (
        questions
        + [
            "Who has the draft now?",
            "Did they push back the upgrade?",
            "When is the maintenance visit?",
        ]
    )[i]
    tests = []
    for echo in (False, True):
        options = dict(question=q, echo=echo)
        baseline = retrieval(p, top, noise, **options)
        tests.append(
            dict(
                question=q,
                echo=echo,
                before=bool(baseline["quote"]),
                selected=bool(lookup(p, top, noise, **options)),
            )
        )
    return tests
