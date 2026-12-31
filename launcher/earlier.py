"""What a sentence means after the one before it: "their email" is that of whoever was just named, and "no, it's 12" is a new count."""

import re

QUICK = dict(p.split("=") for p in ("u=you ur=your r=are cn=can pls=please plz=please wen=when wil=will wll=will tel=tell bak=back b=be hw=how hwo=how mcuh=much mch=much dose=does ow=owe ows=owes teh=the wat=what wht=what wats=what's "
                                       "whos=who's abt=about bcz=because cuz=because tmrw=tomorrow tmr=tomorrow thx=thanks y=why gt=get hv=have shd=should nxt=next wk=week inv=invoice ordr=order custmer=customer machin=machine").split())


def spelled(text):
    """Words typed in a hurry, written out. One of them alone may be meant as it stands, two aren't. Pasted rows, names and codes such as B-2 stay."""
    said, word = str(text), r"(?<![\w-])[a-z]+(?![\w-])"
    if len(said) > 300 or re.search(r"[\n\t|;]", said) or sum(w in QUICK for w in re.findall(word, said)) < 2:
        return said
    return re.sub(r"\bmil(?= ?\d)", "mill", re.sub(word, lambda m: QUICK.get(m[0], m[0]), said))


def before(said):
    """What was asked and answered just before, if the page sent it in a form that makes sense."""
    said = said if isinstance(said, dict) else {}
    ask_, answer = said.get("ask"), said.get("answer")
    return (ask_[:4000], answer[:1500]) if isinstance(ask_, str) and isinstance(answer, str) and ask_.strip() else None


def talk(said):
    """The whole conversation so far, as [(asked, answered)], as far as the page sent it in a form that makes sense."""
    return [pair for one in (said if isinstance(said, list) else [])[-20:] if (pair := before(one))]


def things(desk, text):
    """The records that the sentence calls by name, as they are written there, and what each is. "The lathe" is Lathe 3 if there is one lathe."""
    found = desk.called(text)
    if not found:  # "Halcyon" is Halcyon Orbital, also in a sentence full of slips.
        from . import memory
        said = set(re.findall(r"[a-z]{5,}", str(text).lower()))
        found = [{"kind": "customer", "names": [n]} for n in memory.names(desk) if n.split()[0].lower() in said][:3]
    return [name for f in found for name in f["names"]], list(dict.fromkeys(f["kind"] for f in found))


def referred(desk, text, said):
    """"What's their email?" after "Who owes most?" means the one that was just named, if it was one."""
    earlier = before(said)
    if not earlier or not (m := re.search(r"(?i)\b(?:their|his|her|its|theirs)\b|\b(?:they|them|he|she|him)\b", text)) or things(desk, text)[0]:
        return text
    for one in (earlier[1], earlier[0]):
        names = things(desk, one)[0]
        if len(names) == 1:
            return text[:m.start()] + names[0] + ("’s" if m[0].lower() in ("their", "his", "her", "its", "theirs") else "") + text[m.end():]
    return text


def corrected(text, said):
    """"No, it's 12" after "Star tracker: 9 in stock." is a new count. It is shown as a change and waits for the yes."""
    was, now = re.match(r"([^:]+): [\d,.]+ in stock\.", str((said or {}).get("answer") or "")), re.search(r"\b\d[\d,]*\b", str(text))
    return f"set the stock of {was[1]} to {now[0]}" if was and now and re.match(r"(?i)(?:no|nope|wrong|that|it|there|we|actually|i)\b", str(text).strip()) and len(str(text).split()) < 14 and not str(text).strip().endswith("?") else text
