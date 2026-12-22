#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
entry=desktop/replay.py
if [ "${1:-}" = "--probe" ]; then entry=desktop/probe.py; shift; fi
exec /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' .tools/training/bin/python -I "$entry" "$@"
