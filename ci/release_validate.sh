#!/usr/bin/env bash
# Release checks for a real, isolated Apple-silicon Mac. No downloads or cloud keys.
# This script does not publish anything and does not turn skipped tests into passes.
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build/evidence/release
out="$PWD/.build/evidence/release"
export CARGO_NET_OFFLINE=true
if [ -x "$PWD/.tools/cargo/bin/cargo" ]; then
  export CARGO_HOME="$PWD/.tools/cargo" RUSTUP_HOME="$PWD/.tools/rustup"
  export PATH="$CARGO_HOME/bin:$PATH"
fi
export PYTHON="${PYTHON:-python3}"
export RATTLEOS_TEST_BINARY="$PWD/.build/host/policy-host"
overall=0
: > "$out/summary.txt"
run() {
  local name="$1"; shift
  printf '\n=== %s ===\n' "$name"
  "$@" 2>&1 | tee "$out/$name.log"
  local code=${PIPESTATUS[0]}
  printf '%s: %s (exit %s)\n' "$name" "$([ "$code" -eq 0 ] && echo PASS || echo FAIL)" "$code" | tee -a "$out/summary.txt"
  if [ "$code" -ne 0 ]; then overall=1; fi
}
if [ "$(uname -sm)" != "Darwin arm64" ]; then
  echo "This script is for Apple-silicon macOS; use ci/linux.sh on the proof runner." >&2
  exit 1
fi
run host-capabilities "$PYTHON" -c 'import socket,subprocess; s=socket.socket(); s.bind(("127.0.0.1",0)); s.close(); subprocess.run(["/usr/bin/sandbox-exec","-p","(version 1) (allow default)","/usr/bin/true"], check=True); print("Loopback and Seatbelt available")'
# The normal host must allow these; otherwise hundreds of dependent tests would fail.
if [ "$overall" -ne 0 ]; then
  echo "Host facilities unavailable. Run on a normal Mac Terminal, not a restricted execution sandbox." >&2
  exit 1
fi
run prebuilt "$PYTHON" -c 'import launch; assert launch.install_prebuilt(), "Prebuilt programs do not match sources"'
run contracts make check-contracts check-models
run python "$PYTHON" -m unittest discover -s tests
run engine cargo test --offline --release --locked --manifest-path engine/Cargo.toml
run static "$PYTHON" ci/check.py page type twice one leaks test_workspace
run offline "$PYTHON" ci/offline.py
run knowledge "$PYTHON" examples/pilot/run.py --json
run governance "$PYTHON" examples/pilot/governance.py
run budget "$PYTHON" examples/pilot/budget.py
run browser "$PYTHON" ci/browser_smoke.py
run package make package
run archive bash -c 'cd dist && shasum -a 256 -c RattleOS-darwin-arm64.zip.sha256'
echo "Mac validation exit: $overall" | tee -a "$out/summary.txt"
echo "Linux proof evidence is a separate gate. This command does not publish or certify it."
exit "$overall"
