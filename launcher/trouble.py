"""A failed build or deployment, read the way the best person on the team reads it. People who wait come first: back to what worked, if something was
released. Then the first real fault, since everything below it mostly follows from it. Then the smallest repair, and one check so that it stays gone.

A log is read here with fixed rules and no model, and nothing of it is kept. What looks like a password or a token isn't shown again."""

from collections import Counter
import re

from .colleagues import count

NOISE = re.compile(r"(?i)exit(?:ed with)? (?:code|status) \d+\.?$|^npm (?:err!|error) (?:a complete log|code \w+$|errno)|0 (?:errors?|failed)|test result: ok|\.\.\. ok$|^warning|deprecat|error-?handling|if-no-files|continue-on-error|^\s*(?:#|//)|^\s+(?:raise|except|catch|throw|assert|self\.|return)\b")
SECRET = re.compile(r"(?i)\b(?:gh[pousr]_\w{20,}|github_pat_\w+|AKIA[0-9A-Z]{16}|sk-[\w-]{16,}|xox[abp]-[\w-]+|eyJ[\w-]+\.[\w-]+\.[\w-]+)|((?:password|passwd|secret|token|api_?key)\s*[=:]\s*)\S+|(://[^/\s:@]+:)[^@\s]+(?=@)")

# What it is: the words that give it away, what broke, what to do first, the smallest repair, and what keeps it from coming back. {0} is what the words name.
CAUSES = (
    ("image", r"(?:ImagePullBackOff|ErrImagePull)", "The cluster can’t fetch the image.", "kubectl describe pod POD, and read the last event: a wrong name, a missing tag or no right to fetch it", "Name the exact version that was pushed, or give the cluster the key to the registry", "Let the release wait until the image can be fetched"),
    ("memory", r"(?:OOMKilled|exit code 137|JavaScript heap out of memory|Killed process|std::bad_alloc|MemoryError|out of memory)", "It ran out of memory and was stopped.", "Look at how much it used before and since when that is more", "Give it twice the memory now, and look for what grew after that", "A warning at 80% of the limit"),
    ("crash", r"(?:CrashLoopBackOff|Back-off restarting failed container)", "The program starts, stops and starts again.", "kubectl logs --previous POD. The reason stands in the last lines before it stopped", "Repair what those lines name. It’s mostly a setting that is missing", "Start the image once with the real settings before each release"),
    ("probe", r"(?:Readiness probe failed|Liveness probe failed|exceeded its progress deadline|timed out waiting for the condition)", "The new version never said that it’s ready.", "kubectl logs POD, then call its health page from inside", "Repair the start, or give it the time that it really needs", "The same health check in the build, before the release"),
    ("disk", r"(?:No space left on device|ENOSPC)", "The disk is full.", "Delete old images and caches on that machine", "Clear them at the end of each build", "A warning at 80% full"),
    ("limit", r"(?:toomanyrequests|You have reached your (?:unauthenticated )?pull rate limit|API rate limit exceeded|HTTP (?:Error )?429)", "Somebody else’s limit was reached.", "Run it again in an hour, if nobody waits for it", "Sign in when fetching, and keep what was fetched in a cache", "Keep the images and packages that you need in a store of your own"),
    ("rights", r"(?:Resource not accessible by integration|denied: requested access|permission_denied|(?:HTTP |status:? ?|error:? ?)(?:401|403)\b|Authentication failed|could not read Username|AccessDenied|not authorized to perform|Bad credentials|unauthorized: )", "It wasn’t let in.", "See whether the key ran out or was changed, and when", "Give this one job the one right it is missing, and not more", "A key that renews itself, so that none can run out unnoticed"),
    ("script", r"(?:\S+\.sh: Permission denied|cannot execute binary file|exec format error)", "The file can’t be run on this machine.", "See whether it may be run, and for which kind of processor it was built", "git update-index --chmod=+x FILE, or build the image for linux/amd64 and linux/arm64", "Build on the kind of machine that it will run on"),
    ("lock", r"(?:can only install packages when your package(?:-lock)?\.json|lock ?file (?:is not up to date|needs to be updated|would be updated)|pyproject\.toml changed significantly|the lock file .{0,60}needs to be updated)", "The list of packages and its lock file don’t agree.", "Make the lock file anew on your computer and look at what changed", "Commit both files together", "A check that refuses a change to one without the other"),
    ("versions", r"(?:ResolutionImpossible|conflicting dependencies|ERESOLVE|No matching distribution found for (\S+)|failed to select a version for|Could not find a version that satisfies the requirement (\S+)|notarget)", "No set of package versions fits together{for0}.", "Compare with the versions of the last build that passed. Something new came out since then", "Pin the one package that moved to the version from before", "A lock file, and new versions only through a change that is tested"),
    ("module", r"(?:ModuleNotFoundError: No module named '([\w.]+)'|Cannot find (?:module|package) '([^']+)'|error\[E0432\]: unresolved import `([^`]+)`|ImportError: cannot import name '(\w+)')", "It needs {0}, and that isn’t there.", "See whether it was ever in the list of packages, or only on somebody’s computer", "Add {0} to the list, or the file to the commit if it’s your own", "Install from that list alone in the build, as it’s done here"),
    ("tool", r"(?:(?:^|: )(?:line \d+: )?([\w.+-]+): (?:command )?not found|'([\w.+-]+)' is not recognized|Unable to locate a (Java) Runtime)", "The machine has no program called {0}.", "See whether the machine’s image changed since the last build that passed", "Install {0} in a step of its own, with its version", "Name the exact image of the build machine, never latest"),
    ("file", r"(?:FileNotFoundError: \[Errno 2\] No such file or directory: '([^']+)'|ENOENT: no such file or directory, \w+ '([^']+)'|failed to compute cache key.*?\"?(/\S+?)\"?: not found|COPY failed: .*?(\S+): no such file|cannot stat '([^']+)'|can't open file '([^']+)')", "{0} isn’t there at that moment.", "Look for the step that makes this file. It was left out, failed quietly, or runs later", "Make it before the step that needs it, or commit it if nothing makes it", "Let the step that makes it fail loudly if the file is missing afterwards"),
    ("setting", r"(?:KeyError: '([A-Z][A-Z0-9_]{2,})'|(?:environment variable|env var|secret) [\"'`]?([A-Z][A-Z0-9_]{2,})[\"'`]? (?:is |was )?(?:not set|missing|required|undefined)|([A-Z][A-Z0-9_]{2,}): (?:unbound variable|parameter not set))", "The setting {0} is missing.", "See whether it exists for this branch. Changes from a fork never get your secrets", "Set {0} where this job runs", "Check all settings in the first second of the start, and name the one that’s missing"),
    ("net", r"(?:Could not resolve host|Temporary failure in name resolution|ETIMEDOUT|ECONNRESET|i/o timeout|Connection (?:timed out|reset by peer)|TLS handshake timeout|503 Service Unavailable|502 Bad Gateway)", "The network, or somebody at its other end, didn’t answer.", "Run it once more. If it passes, it wasn’t your change", "Try three times with a pause, for this one step only", "Keep what you fetch in a cache, so that a bad hour of others isn’t yours"),
    ("refused", r"(?:Connection refused|ECONNREFUSED|could not connect to server)", "Something that has to run beside it doesn’t.", "See whether the database or service was started, and under which name", "Wait until it says that it’s ready, and only then go on", "A health check for each service in the build"),
    ("waited", r"(?:TimeoutExpired|\bTimeout \d+ ?ms exceeded|\btimed out after \d[\d.]* ?(?:s|sec|seconds|m|minutes)\b)", "It waited for something that never came.", "See what it waited for, and whether that still has the same name and still starts", "Repair that. A longer wait only hides it", "Wait for a state, never for a number of seconds"),
    ("time", r"(?:exceeded the maximum execution time|The operation was canceled|The job running on runner .* has exceeded)", "It took too long and was cut off.", "Find the last line with a time on it. Whatever came after that hangs", "Give that one step a limit of its own, so that it fails where it hangs", "Watch how long the build takes each week"),
    ("workflow", r"(?:Invalid workflow file|mapping values are not allowed|did not find expected key|Unrecognized named-value)", "The build’s own description can’t be read.", "Go to the line that it names. It’s mostly the spaces at its beginning", "Repair that line and nothing else", "A check of these files before they’re committed"),
    ("clash", r"(?:address already in use|EADDRINUSE|port is already allocated)", "Two programs want the same port.", "See what still runs there from the build before", "Let the system give each test a free port", "End what a test started, also when it fails"),
    ("merge", r"(?:CONFLICT \(content\)|Automatic merge failed|<<<<<<< )", "Two people changed the same lines.", "Ask whoever wrote the other half what they wanted", "Join both by hand, and run the tests on the result", "Smaller changes, brought together each day"),
    ("types", r"(?:error TS\d+: (.{4,120})|SyntaxError: (.{4,120})|error\[E\d+\]: (.{4,120})|: error: (.{4,120}\[[\w-]+\]))", "The code can’t be read as it is: {0}", "Open the place that it names", "Repair that place. The errors below it often go away with it", "The same check on your computer before each commit"),
    ("test", r"(?:AssertionError(?:: (.{1,160}))?|Expected:? .{1,80} (?:to |Received)|assertion (?:`[^`]*` )?failed)", "A test found something else than it expects{colon0}.", "Run that one test on your computer. Then ask which of the two is right, the code or the test", "Change the one that’s wrong. Never make a test softer only so that it passes", "Leave the test. It did its work"),
    ("other", r"^(?:\S+ )?((?:[A-Za-z_][\w.]*)?(?:Error|Exception|Panic): .{3,200})|^(?:fatal|error): (.{3,200})|thread '.*' panicked at (.{3,200})", "It stopped with: {0}", "Make it happen again on your computer, with the same versions", "Halve the changes since the last build that passed, until one is left. That one did it", "A test that fails with this fault and passes without it"),
)
RELEASED = re.compile(r"(?i)deployment\.apps/\S+ (?:configured|created)|kubectl (?:apply|set image|rollout)|helm upgrade|rollout status|terraform apply|Apply complete|successfully deployed|promoting|traffic (?:shifted|migrated)|CrashLoopBackOff|ImagePullBackOff|progress deadline")
LOG = re.compile(r"(?m)^(?:##\[|npm (?:ERR!|error)|Traceback \(most|Step \d+/\d+|\d{4}-\d\d-\d\dT[\d:.]+Z|FAILED |E   |error\[E|\s+at .+:\d+:\d+\)?$|Error: |ERROR: |fatal: |\[ERROR\])")
SAID = re.compile(r"(?i)\b(?:ci ?/ ?cd|ci|cd|build|pipeline|deploy(?:ment|s)?|release|rollout|pods?|github actions?|jenkins)\b.{0,50}\b(?:fail\w*|broken?|broke|red|stuck|down|crash\w*|hang\w*|error\w*|issues?|problems?|doesn[’']?t work|not working)\b|\b(?:fail\w*|broken|red|stuck)\b.{0,20}\b(?:ci|build|pipeline|deploy\w*|release|rollout)\b")


def lines(text):
    """The log without colors, times and the names that GitHub puts in front."""
    out = []
    for line in re.split(r"\r?\n|\u2003", str(text)):
        line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]|\ufeff", "", line)
        line = re.sub(r"^(?:[^\t]{0,80}\t){0,2}(?:\d{4}-\d\d-\d\dT[\d:.]+Z ?)?", "", line)
        out.append(line.rstrip())
    return out


FAULT = re.compile(r"(?i)\b(?:error|err!|fatal|exception|exit(?:ed with)? (?:code|status)|\w+(?:Error|Exception|Expired))\b")  # One line is enough if it says so itself.


def is_log(text):
    held = lines(text)
    known = any(re.search(c[1], line) for c in CAUSES[:-2] for line in held[:4000])
    return known and (len(held) > 2 or bool(FAULT.search(text))) or len(held) > 2 and bool(LOG.search("\n".join(held)))


def wanted(text):
    return is_log(text) or len(str(text)) < 300 and bool(SAID.search(str(text)))


def shown(line):
    return SECRET.sub(lambda m: (m[1] or m[2] or "") + "(hidden)", line.strip())[:220]


def found(text):
    """Each fault with its place, in the order in which they came: [(line number, cause, what the words name, line)]."""
    out = []
    for n, line in enumerate(lines(text), 1):
        if NOISE.search(line) or len(line) > 3000:  # A line that long is packed code, and no message.
            continue
        for cause in CAUSES:
            if m := re.search(cause[1], line):
                out.append((n, cause, next((g for g in m.groups() if g), ""), line))
                break
    return out


def fill(words, name):
    name = name.strip(" .")
    for mark, before in (("{for0}", " for "), ("{colon0}", ": ")):
        words = words.replace(mark, before + name if name else "")
    return words.replace("{0}", name or "it")


def answer(text):
    if not wanted(text):
        return None
    if not is_log(text):
        return {"id": "trouble", "drawer": None, "say": "If people notice it, go back first and look for the cause afterwards.", "more": "Then paste the log of the first step that turned red, from its beginning. I’ll find the fault in it.",
                "rows": [["Kubernetes", "kubectl rollout undo deployment/NAME"], ["Helm", "helm rollback NAME"], ["Cloud Run, or something like it", "Send all traffic to the version before"], ["Nothing was released yet", "Leave what runs alone. You have time"]], "how": "", "asks": []}
    faults, whole = found(text), "\n".join(lines(text))
    if not faults:
        return {"id": "trouble", "drawer": None, "say": "The cause isn’t in this part.", "more": "Paste the log of the first step that turned red, from its beginning. The last lines only say that it stopped.", "rows": [], "how": "", "asks": []}
    # A named cause goes before a bare message, and a failed test before neither: it often only shows what broke earlier.
    n, cause, name, line = next((f for f in faults if f[1][0] not in ("other", "test")), None) or next((f for f in faults if f[1][0] == "other"), faults[0])
    if faults[0][1][0] == "test" and cause[0] == "other":
        n, cause, name, line = faults[0]
    line, bare = shown(line), name
    same = Counter((f[1][0], f[2]) for f in faults)[(cause[0], bare)]
    name = shown(name)  # It goes into the headline, so nothing secret may be in it.
    at = lines(text)[max(0, n - 60):n - 1][::-1]
    inside = next((m[1] for x in at if (m := re.match(r"(?:ERROR|FAIL|FAILED|---- )[: ]*([\w.:/\[\]-]*test[\w.:/\[\]-]*)", x))), None)
    if "/" in name and " " not in name:  # The last part of a path says it. The whole path stands in the line below.
        name = name.rstrip("/").rsplit("/", 1)[-1]
    name = name if len(name) < 110 else name[:100].rsplit(" ", 1)[0] + "…"
    others = len(faults) - same
    live = bool(RELEASED.search(whole))
    first = "Go back to the version before, so that nobody waits: kubectl rollout undo deployment/NAME" if live else cause[3]
    rows = [["Line " + f"{n:,}", line], *([["Then", cause[3]]] if live else []), ["Smallest repair", fill(cause[4], name)], ["So that it stays gone", fill(cause[5], name)]]
    if inside:
        rows.insert(1, ["In the test", inside])
    if same > 1:
        rows.insert(1, ["The same again", f"{same - 1:,} more times. It’s one fault, not {same:,}"])
    if others:
        rows.append(["Leave for later", f"{count(others, 'other message')}. Look again once this one is gone"])
    return {"id": "trouble", "drawer": None, "say": fill(cause[2], name), "more": f"Do this first: {first}.", "rows": rows, "asks": [],
            "how": ("As far as the log shows, something was released. " if live else "The log shows no release, so what your users have now wasn’t touched. ") + "Read with fixed rules, and nothing of it is kept.",
            "copy": "\n".join([fill(cause[2], name), "", f"First: {first}.", *[f"{a}: {b}" for a, b in rows], ""]), "press": ["Copy this for the team", "Copied."]}
