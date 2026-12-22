# How the Claude launcher and Core fit together

The launcher prepares a workspace for a Claude Code process. Core makes decisions over a private pipe. They can share a model selection and host measurements. A running Claude Code process has its own context and tools. A setup folder by itself does not connect those tools or that context to Core.

## Use the merged version

From the repository root, run `make review` to list existing setups without starting Claude, cloning repositories or executing any stored command. The review reads bounded JSON files. It compares the names declared in setup.json with the keys in .mcp.json. A matching name says nothing about command identity or what a live process loaded.

Run `python3 launch.py`, or open RattleOS.command on a Mac. It uses the Rust projection and Metal probe in prebuilt/ if their hashes match prebuilt/manifest.json and the manifest matches the current sources. Otherwise it builds them, which needs Rust. The hashes catch stale or damaged files. They are not a signature, and the programs carry no proof verdict. `make launcher-host` always builds. The server binds to loopback on port 4180. It prints a private link and opens it. The part after # is the token that every request needs, so the plain address alone shows no data and can change nothing. For a disposable workspace, after building the host executable, run the following command.

```sh
python3 -m launcher --host-projection --home "$(mktemp -d)" --port 4181
```

Use `make launcher-linux` to require the Bazel Rattle build. The server never switches engines automatically. The setup UI displays the selected engine. The inspector runs five fixed requests against it. The browser cannot provide an opcode.

## What was integrated

| Original launcher or prototype | Merged implementation | Scope |
|---|---|---|
| Local model catalog and GPU picker | launcher/index.html, launcher/policy.py, infra/fabric | Use Core discovery and the selected device's memory estimate. Only local setups store an accelerator. |
| Claude cloud profile | launcher/__main__.py, kernel/sys_gate.rt | Require explicit cloud consent. Claude Code handles credentials, model availability and charges. |
| Repository, MCP and skill setup | launcher/__main__.py | Keep the original folder format. Require a separate decision for direct MCP servers. |
| Overflow-safe window check | kernel/sys_gate.rt and kernel/specs/Gate.antt | Apply the prototype's subtraction check to model weights and context. AnTT expresses the bound as a sum over natural numbers. |
| JavaScript kernel demo | Inspect Core decisions in the UI | Exercise the actual selected policy process with fixed examples. |
| Earlier 64-page pager, 32-entry boolean permissions and tag demo | Existing Core MMU, grant table, protected provider operations | Keep the stateful Core design. The earlier crate and its untested proof scripts remain separate in the original checkout. |

The original launcher and existing setups stay in place. Start the merged entry point to use these checks. Opening a setup from the new UI rechecks memory and consent and compares the generated files to the approved plan. For a cloud setup it also sends Claude one short request, because `claude auth status` accepts a saved login that the API refuses. This comparison cannot prevent simultaneous file changes by a process with write access. The stored record is informational and unsigned. Existing sessions are never given a new approval retroactively.

## Decision boundary

1. Python obtains the selected model, explicit user choices, tool count and device measurement. Catalog weights and a 4 GiB context allowance are estimates. They cannot reserve device memory.
2. The broker calls ROS1 operation 43. Local placement requires positive weights and context that fit together. Cloud placement requires explicit consent. Both paths require separate consent when the tool count is positive.
3. A rejection stops setup before directory creation. Approval permits creating a new private folder, including the requested repository clone and optional model preparation. It grants no kernel capabilities.
4. The generated start.sh invokes Claude Code or Ollama. Running the script directly bypasses the launcher's second check. Built-in Claude tools, installed skills, custom servers and downloaded packages can act with the user's privileges. Review them separately.

Core's snapshot MCP gate, KV pager, model budget and cryptographic worker operate only on requests routed through their broker APIs. The launcher does not intercept Claude Code's network traffic, access its KV cache, meter its billing, or put direct MCP processes inside Bubblewrap. A local model can still use networked tools. Keep credentials out of saved server arguments and skill files.
