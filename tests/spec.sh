#!/bin/sh
set -eu
cd "$TEST_SRCDIR/$TEST_WORKSPACE"
exec python3 tests/spec.py
