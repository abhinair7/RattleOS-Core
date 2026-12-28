"""Local export checks. No network, model, telemetry or storage of matched values."""
import re
from pathlib import Path
from zipfile import ZipInfo, ZIP_DEFLATED

# Shared with the repository check. Preserve its original path and key checks.
KEYS = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/]{40}|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    rb"|\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}"
    rb"|\bsk-(?:ant-|proj-)[A-Za-z0-9_-]{24,}|\bhf_[A-Za-z0-9]{34}\b|/Users/(?!you\b)[a-z][a-z0-9]+/"
    rb"|(?i:\b(?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql|redis[s]?|amqps?|https?)://[^\s/:@]+:[^@\s/]+@)"
    rb"|(?i:\bauthorization[\x22']?\s*[:=]\s*[\x22']?bearer[ \t]+[a-z0-9._~+/-]{16,})"
)
FIELDS = {"apikey", "password", "passwd", "clientsecret", "privatekey", "accesstoken",
          "refreshtoken", "authorization", "secretaccesskey", "awssecretaccesskey", "token",
          "connectionstring", "databaseurl", "mongouri", "secret", "signingkey"}
WARNING = ("Export blocked. Remove credentials and private paths, then try again. "
           "If a real credential was already shared, revoke or rotate it.")

def snapshot(name, description, data):
    pending = [name, description, data]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            for key, item in value.items():
                if re.sub('[^a-z0-9]', '', key.casefold()) in FIELDS and item is not None and item != "":
                    raise ValueError(WARNING)
                pending.extend((key, item))
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str) and KEYS.search(value.encode("utf-8", "replace")):
            raise ValueError(WARNING)


def archive_entry(archive, root, name, source):
    """Check the actual bytes being zipped. Only upstream library links may resolve internally."""
    root = root.resolve()
    path = source.resolve(strict=True)
    parts = Path(name).parts
    library = root / "references/rattle/antt"
    internal = name.startswith("references/rattle/antt/lib/") and library in path.parents
    if (not parts or Path(name).is_absolute() or root not in path.parents or not path.is_file()
            or (source != path and not internal) or "\\" in name
            or any(p in {"..", ".local", ".git", ".tools", ".ssh", ".aws", ".npmrc", ".netrc"}
                   or p.lower() == ".env" or p.lower().startswith(".env.")
                   or p.lower().endswith((".pem", ".p12", ".pfx", ".key", ".sqlite", ".sqlite3"))
                   for p in parts)):
        raise ValueError("Export blocked. Remove private files or unexpected links from the project.")
    info = ZipInfo.from_file(path, "RattleOS-Core/" + name)
    data = path.read_bytes()
    if KEYS.search(name.encode()) or KEYS.search(data):
        raise ValueError(WARNING)
    archive.writestr(info, data, compress_type=ZIP_DEFLATED)
