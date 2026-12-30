#!/bin/sh
# For a network without internet. With internet, on the same kind of computer:  sh offline.sh pack
# Carry this folder over. Without internet:                                    sh offline.sh install
set -eu
cd "$(dirname "$0")"
case "${1:-}" in
  pack)
    rm -rf wheels
    python3 -m pip download --only-binary=:all: -d wheels "pydantic>=2" numpy fastapi uvicorn
    (cd wheels && shasum -a 256 *.whl > SHA256SUMS)
    echo "Packed. Write down this number and compare it on the other side: $(shasum -a 256 wheels/SHA256SUMS | cut -c1-64)"
    ;;
  install)
    echo "This has to be the number from the other side: $(shasum -a 256 wheels/SHA256SUMS | cut -c1-64)"
    (cd wheels && shasum -a 256 -c SHA256SUMS > /dev/null) || { echo "A file was changed on the way. Nothing was installed."; exit 1; }
    python3 -m venv .venv
    .venv/bin/python -m pip install --no-index --find-links wheels wheels/*.whl
    echo "Start it with: PYTHONPATH=src .venv/bin/uvicorn service.api:app"
    ;;
  *) echo "Say pack or install."; exit 2 ;;
esac
