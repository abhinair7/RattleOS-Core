"""Keys for connections. They are kept by the operating system, or read from an environment variable that the person names.

A key never goes into a file of ours, a command's arguments or the browser. A connection only holds a reference to it. What a service gives after a
sign-in can be longer than the keychain takes in one piece. It is kept in parts, and the name itself holds how many there are and what they add up to.
"""

import hashlib
import os
import re
import secrets
import shutil
import subprocess
import sys

SERVICE = "RattleOS"
NAME = re.compile(r"[A-Za-z0-9._/-]{1,200}")
PART, LONGEST = 1500, 15_000
PARTS = re.compile(r"mellobell-parts:([0-9a-f]{8}):(\d{1,2}):([0-9a-f]{64})")
VARIABLE = re.compile(r"env:[A-Za-z_][A-Za-z0-9_]{0,127}")


def keeper():
    """What keeps keys on this computer, in words for people, or None."""
    if sys.platform == "darwin":
        return "the macOS keychain"
    return "the system keyring" if shutil.which("secret-tool") else None


def run(words, text=None):
    return subprocess.run(words, input=text, capture_output=True, text=True, timeout=30)


def put(name, secret):
    before = whole(name)
    if isinstance(secret, str) and PART < len(secret) <= LONGEST:
        pieces, run_ = [secret[n:n + PART] for n in range(0, len(secret), PART)], secrets.token_hex(4)
        for n, piece in enumerate(pieces):
            one(f"{name}.{run_}.{n}", piece)
        one(name, f"mellobell-parts:{run_}:{len(pieces)}:{hashlib.sha256(secret.encode()).hexdigest()}")
    else:
        one(name, secret)
    clear(name, before)


def whole(name):
    """What stands under this name itself, or None."""
    try:
        return read(name)
    except ValueError:
        return None


def clear(name, held):
    if held and (m := PARTS.fullmatch(held)):
        for n in range(int(m[2])):
            remove(f"{name}.{m[1]}.{n}")


def one(name, secret):
    if not NAME.fullmatch(name) or not isinstance(secret, str) or not re.fullmatch(r"[\x21-\x7e]{1,1500}", secret):
        raise ValueError("A key is one word without spaces, of at most 1,500 characters.")
    if sys.platform == "darwin":
        # Through standard input and as hex, so that other programs can't see it among the arguments.
        done = run(["security", "-i"], f"add-generic-password -U -s {SERVICE} -a {name} -X {secret.encode().hex()}\n")
    elif keeper():
        done = run(["secret-tool", "store", "--label", f"RattleOS {name}", "service", SERVICE, "account", name], secret)
    else:
        raise ValueError("This computer has no keyring. Put the key in an environment variable, and write env: and its name.")
    if done.returncode or read(name) != secret:
        raise ValueError(f"The key couldn't be saved in {keeper()}.")


def get(reference):
    """The key that a reference points to. Fails instead of returning nothing."""
    if VARIABLE.fullmatch(reference):
        value = os.environ.get(reference[4:])
        if not value:
            raise ValueError(f"The environment variable {reference[4:]} isn't set.")
        return value
    for last in (False, True):  # While it is being renewed, the old parts can go in the middle of reading them.
        value = read(reference)
        if not (m := PARTS.fullmatch(value)):
            return value
        try:
            value = "".join(read(f"{reference}.{m[1]}.{n}") for n in range(int(m[2])))
        except ValueError:
            if last:
                raise
            continue
        if hashlib.sha256(value.encode()).hexdigest() == m[3]:
            return value
    raise ValueError("The key isn't whole any more. Enter it again.")


def read(reference):
    if not NAME.fullmatch(reference):
        raise ValueError("Unknown key")
    if sys.platform == "darwin":
        done = run(["security", "find-generic-password", "-s", SERVICE, "-a", reference, "-w"])
    elif keeper():
        done = run(["secret-tool", "lookup", "service", SERVICE, "account", reference])
    else:
        raise ValueError("This computer has no keyring.")
    if done.returncode or not done.stdout.strip():
        raise ValueError("The key isn't in the keychain any more. Enter it again.")
    return done.stdout.rstrip("\n")


def drop(name):
    if NAME.fullmatch(name) and not VARIABLE.fullmatch(name):
        clear(name, whole(name))
        remove(name)


def remove(name):
    if sys.platform == "darwin":
        run(["security", "delete-generic-password", "-s", SERVICE, "-a", name])
    elif keeper():
        run(["secret-tool", "clear", "service", SERVICE, "account", name])
