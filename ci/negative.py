"""Mutation controls: AnTT must reject the weakened guards at the intended theorem."""

import os, subprocess, pathlib, sys

for module, old, new, goal in [
    ("Gate", "(eqb trusted 1)", "(eqb trusted 0)", "workflow_guard"),
    ("Gate", "(ltb peak ceiling)", "(leb peak ceiling)", "trace_bounds"),
    (
        "Mmu",
        "(leb count (initialized - offset))",
        "(leb count (initialized - offset + 1))",
        "bounded_copy",
    ),
    ("Gate", "(eqb right 1)", "(eqb right 0)", "authorized_queue"),
    ("Gate", "(eqb consent 1)) 1", "(eqb consent 0)) 1", "cloud_consent"),
    ("Gate", " && (eqb private 0)", "", "private_stays"),
    ("Shield", "(counter + 1)", "(counter)", "advance"),
    ("Split", "last_part file a b = mix (mix file a) b", "last_part file a b = mix file a", "two_open"),
    ("Once", "next unknown e = unknown", "next unknown e = ready", "waits_for_a_word"),
    ("Once", "leaves unknown e = 0", "leaves unknown e = 1", "at_most_once"),
    ("Once", "next sent lost = unknown", "next sent lost = ready", "at_most_once"),
]:
    result = subprocess.run(
        [sys.executable, "ci/lemmas.py"],
        capture_output=True,
        text=True,
        env=dict(os.environ, ROS_MUTANT=module + "|" + old + "|" + new),
    )
    log = result.stdout + result.stderr
    if result.returncode == 0 or goal not in log or "Parse:" in log or "Scope:" in log:
        raise RuntimeError("mutation failed to exercise " + goal + "\n" + log[:3000])
    print("Rejected mutation at", goal)
