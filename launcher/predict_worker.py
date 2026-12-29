"""Isolated Python import path for the optional CPU comparison. No desktop access."""
from datetime import date
import json
from pathlib import Path
import sys


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from apps.predictions import compare
    from apps.specialists import LocalModels

    task, known, future, a, b, limits = json.load(sys.stdin)
    for row in known + future:
        row[0] = date.fromisoformat(row[0])
    result = compare(task, known, future, a, b, LocalModels(sys.argv[1]), *limits)
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
