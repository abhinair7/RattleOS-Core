#!/usr/bin/env bash
# Run only on an isolated, disposable Linux runner without cloud credentials.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build/evidence
python3 ci/references.py --fetch
bash ci/doctor.sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --disable-pip-version-check -r requirements.txt
rustup toolchain install nightly-2026-08-15 --profile minimal
make bootstrap 2>&1 | tee .build/evidence/bootstrap.log
make local 2>&1 | tee .build/evidence/local.log
make prove 2>&1 | tee .build/evidence/proof.log
make test 2>&1 | tee .build/evidence/test.log
make elf-layout
sha256sum rattle_*json references/rattle/rattle/build/rattle bazel-bin/runtime/rattleos_runtime > .build/evidence/SHA256SUMS
if git rev-parse --verify HEAD > /dev/null 2>&1; then
    git rev-parse HEAD >.build/evidence/commit
fi
find kernel runtime proofs launcher infra tests mcp_sandboxes x86_bindings ci -type f \
    ! -path '*/target/*' ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum >.build/evidence/source.sha256
