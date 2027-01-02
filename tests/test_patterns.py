"""Ways of writing that have cost us once and may not come back. Each rule names what it cost."""

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILDS = ("search", "match", "fullmatch", "finditer", "findall", "sub", "compile", "split")
LOOPS = (ast.For, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
FEW = {  # The loop is over a few things that one text holds, never over the records, so there is nothing to look for first.
    "launcher/documents.py": "typed",  # The words of one question that were spelled wrong.
    "launcher/ground.py": "wrong",  # The numbers in one answer that don't add up.
    "apps/search.py": "pattern",  # One quotation, looked for in the few pages that were read.
}


def looks_first(node):
    return any(isinstance(n, ast.Compare) and any(isinstance(o, (ast.In, ast.NotIn)) for o in n.ops) for n in ast.walk(node))


def names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def escaped(node):
    """The names whose values go through re.escape anywhere under this node."""
    return {n for c in ast.walk(node) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "escape" for a in c.args for n in names(a)}


def varying(trail):
    """What is different at each turn of the loops around a call, and what was escaped from that on an earlier line of the loop."""
    own, built = set(), set()
    for parent in trail:
        if isinstance(parent, ast.For):
            own |= names(parent.target)
            for line in ast.walk(parent):
                if isinstance(line, ast.Assign) and escaped(line.value) & own:
                    built |= {n for t in line.targets for n in names(t)}
        elif isinstance(parent, LOOPS[1:]):
            own |= {n for g in parent.generators for n in names(g.target)}
    return own, built


def escapes(call, trail):
    """Whether the pattern of this call is built from what the loop is going through."""
    own, built = varying(trail)
    return bool(call.args) and bool(escaped(call.args[0]) & own or names(call.args[0]) & built)


def guarded(call, trail):
    child = call
    for parent in reversed(trail):
        if isinstance(parent, ast.BoolOp) and isinstance(parent.op, ast.And) and any(looks_first(v) for v in parent.values[:parent.values.index(child)]):
            return True
        if isinstance(parent, (ast.If, ast.IfExp)) and child is not parent.test and looks_first(parent.test):
            return True
        if isinstance(parent, LOOPS[1:]) and any(looks_first(test) for g in parent.generators for test in g.ifs if test is not child):
            return True
        if isinstance(parent, ast.For) and child in parent.body and any(isinstance(s, ast.If) and looks_first(s.test) for s in parent.body[:parent.body.index(child)]):
            return True
        child = parent
    return False


def per_record(source):
    """The lines that build a pattern for each of many values without first looking whether the value is there at all."""
    found = []

    def walk(node, trail):
        if (isinstance(node, ast.Call) and getattr(node.func, "attr", "") in BUILDS and getattr(getattr(node.func, "value", None), "id", "") == "re"
                and escapes(node, trail) and not guarded(node, trail)):
            found.append(node.lineno)
        for child in ast.iter_child_nodes(node):
            walk(child, [*trail, node])
    walk(ast.parse(source), [])
    return found


class Patterns(unittest.TestCase):
    def test_the_rule_sees_what_it_should(self):
        slow = "import re\nhit = [n for n in names if re.search(rf'\\b{re.escape(n)}\\b', text)]\n"
        quick = "import re\nhit = [n for n in names if n in text and re.search(rf'\\b{re.escape(n)}\\b', text)]\n"
        loop = "import re\nfor n in names:\n    if n not in text:\n        continue\n    re.sub(re.escape(n), n, text)\n"
        apart = "import re\nfor n in names:\n    each = re.escape(n)\n    re.sub(rf'{each}s?', n, text)\n"
        same = "import re\nfor row in rows:\n    re.fullmatch(re.escape(comma), row)\n"  # One pattern however many rows.
        self.assertEqual([per_record(x) for x in (slow, quick, loop, apart, same)], [[2], [], [], [4], []])

    def test_no_pattern_is_built_for_every_record(self):
        """With 3,000 customers, a pattern for each of them took seconds at every question. Look with `name in text` first."""
        found = [f"{path.relative_to(ROOT)}:{line}" for folder in ("launcher", "apps") for path in sorted((ROOT / folder).rglob("*.py"))
                 if "tests" not in path.parts for source in [path.read_text(encoding="utf-8")] for line in per_record(source)
                 if not (word := FEW.get(str(path.relative_to(ROOT)))) or word not in source.splitlines()[line - 1]]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
