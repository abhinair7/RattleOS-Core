SHELL := /bin/bash
ROOT := $(CURDIR)
PYTHON ?= python3
ifneq ($(wildcard .tools/cargo/bin/cargo),)
export CARGO_HOME := $(ROOT)/.tools/cargo
export RUSTUP_HOME := $(ROOT)/.tools/rustup
export PATH := $(ROOT)/.tools/cargo/bin:$(ROOT)/.tools:$(PATH)
endif
CARGO_MANIFEST := --manifest-path mcp_sandboxes/Cargo.toml --locked --all-features
HOST := $(ROOT)/.build/host/policy-host
RUNTIME := $(ROOT)/bazel-bin/runtime/rattleos_runtime
ANTT ?= $(ROOT)/.build/cargo/release/antt
export ANTT
.DEFAULT_GOAL := local
.PHONY: refs doctor bootstrap graph build prove test verify local rust host models check-models check-contracts test-host test-rust check-linux inventory metal elf-layout clean

refs:
	$(PYTHON) ci/references.py --fetch

doctor:
	bash ci/doctor.sh

bootstrap: doctor
	cd references/rattle/antt && rustup target add x86_64-unknown-linux-musl
	cd references/rattle/rattle && ./bootstrap.sh

graph:
	bazel build --nobuild //:core //:runtime //:checks

.PHONY: proof-plan
proof-plan:
	mkdir -p .build/evidence
	bazel aquery --define=checked=off --run_validations --output=jsonproto 'mnemonic("Rattle.*", deps(//kernel:rattleos_core) + deps(//runtime:rattleos_runtime) + deps(//kernel:core_test))' > .build/proof_graph.json
	$(PYTHON) ci/proof_graph.py .build/proof_graph.json > .build/evidence/proof-plan.txt
	cat .build/evidence/proof-plan.txt

build prove: proof-plan
	test -x references/rattle/rattle/build/rattle
	bazel build --define=checked=off --run_validations //:core //:runtime

test: prove
	bazel test --define=checked=off --run_validations --nocache_test_results //:checks
	RATTLEOS_TEST_BINARY="$(RUNTIME)" $(PYTHON) -m unittest discover -s tests -v
	RATTLEOS_TEST_BINARY="$(RUNTIME)" cargo test $(CARGO_MANIFEST)

verify: check-contracts check-models test elf-layout

host:
	$(PYTHON) ci/host.py

.PHONY: engine
engine: ## The Rust data engine
	CARGO_TARGET_DIR="$(ROOT)/.build/engine" cargo test --release --locked --manifest-path engine/Cargo.toml
	CARGO_TARGET_DIR="$(ROOT)/.build/engine" cargo build --release --locked --manifest-path engine/Cargo.toml

models:
	CARGO_TARGET_DIR="$(ROOT)/.build/cargo" cargo build --manifest-path references/rattle/antt/Cargo.toml --release --locked -p antt

check-models: models
	$(PYTHON) ci/syntax.py
	$(PYTHON) ci/lemmas.py
	$(PYTHON) ci/negative.py

check-contracts:
	$(PYTHON) tests/spec.py
	mkdir -p .build
	$(CC) -std=c11 -Wall -Wextra -Werror tests/ipc/abi.c -o .build/abi
	$(PYTHON) -c 'import pathlib,subprocess; assert subprocess.check_output([".build/abi"]) == bytes.fromhex(pathlib.Path("tests/ipc/start.hex").read_text())'

rust:
	CARGO_TARGET_DIR="$(ROOT)/.build/sandbox" cargo build $(CARGO_MANIFEST)

test-rust: rust host
	CARGO_TARGET_DIR="$(ROOT)/.build/sandbox" RATTLEOS_TEST_BINARY="$(HOST)" cargo test $(CARGO_MANIFEST)

check-linux:
	CARGO_TARGET_DIR="$(ROOT)/.build/sandbox" cargo check $(CARGO_MANIFEST) --all-targets --target x86_64-unknown-linux-gnu

test-host: host
	RATTLEOS_TEST_BINARY="$(HOST)" $(PYTHON) -m unittest discover -s tests -v

local: check-contracts check-models test-host test-rust elf-layout

metal:
	mkdir -p .build
	swiftc -module-cache-path .build/swift-cache infra/fabric/metal.swift -o .build/metal

inventory: host
	$(PYTHON) -m infra --kernel "$(HOST)"

elf-layout:
	$(PYTHON) ci/elf.py

clean:
	$(PYTHON) -c 'from pathlib import Path; import shutil; [shutil.rmtree(p) for p in map(Path,[".build/host",".build/sandbox",".build/cargo",".build/swift-cache"]) if p.is_dir() and not p.is_symlink()]'

.PHONY: check
check: ## Every test, the page and a search for leaked keys
	@if [ -z "$(ONLY)" ] && [ ! -x .build/cargo/release/antt ]; then \
		if [ -e release-files.json ]; then echo "Missing release checker. Restore a verified download."; exit 1; fi; \
		$(MAKE) refs models || exit 1; \
	fi
	$(PYTHON) ci/check.py $(ONLY)

.PHONY: check-edit
check-edit: ## Rebuild locally and replay high-consequence edits against regression cases
	@test -x "$(HOST)" || { echo "Build the local policy host first (make host)."; exit 1; }
	CARGO_TARGET_DIR="$(ROOT)/.build/engine" cargo build --offline --release --locked --manifest-path engine/Cargo.toml
	CARGO_TARGET_DIR="$(ROOT)/.build/engine" cargo test --offline --release --locked --manifest-path engine/Cargo.toml -- decision_tests skill::tests orientation::tests
	node ci/batch_test.mjs
	node ci/scenarios_test.mjs
	RATTLEOS_TEST_BINARY="$(HOST)" $(PYTHON) ci/check.py test_workspace page type twice leaks
	RATTLEOS_TEST_BINARY="$(HOST)" $(PYTHON) ci/edit_cases.py

.PHONY: launcher-host launcher-linux review
launcher-host: host
ifeq ($(shell uname -s),Darwin)
	$(MAKE) metal
endif
	$(PYTHON) -m launcher --host-projection

launcher-linux: prove
	$(PYTHON) -m launcher

review:
	$(PYTHON) -m launcher --review

.PHONY: prebuilt package
prebuilt: ## Build what launch.py ships, for this platform
	$(PYTHON) ci/prebuilt.py

package: ## Zip the project with its prebuilt programs into dist/
	$(PYTHON) ci/package.py
