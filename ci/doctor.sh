#!/usr/bin/env bash
set -euo pipefail
[[ "$(uname -s)-$(uname -m)" == Linux-x86_64 ]] || { echo 'Rattle proof builds require x86-64 Linux' >&2; exit 1; }
grep -qw avx2 /proc/cpuinfo || { echo 'AVX2 required' >&2; exit 1; }
awk '/MemTotal/ {print $2 " KiB total"; if ($2 < 31000000) exit 1}' /proc/meminfo
for command in git awk realpath bazel rustup cargo gcc clang make python3 sha256sum; do
    command -v "$command"
done
[[ "$(bazel --version)" == "bazel $(cat .bazelversion)" ]]
python3 ci/references.py
