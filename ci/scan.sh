#!/bin/sh
# Look for known security holes in every version that infra/locks pins. Sends the names and versions to osv.dev.
# Usage: ci/scan.sh PATH_TO_OSV_SCANNER, from https://github.com/google/osv-scanner
set --  "$1" scan source $(for f in infra/locks/*.txt; do printf -- '-L requirements.txt:%s ' "$f"; done; for f in infra/locks/*/package-lock.json; do printf -- '-L %s ' "$f"; done)
exec "$@"
