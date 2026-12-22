# Separate MCP gate profile

This profile starts new stdio processes. It never changes the original setup, reconnects Claude, or takes ownership of existing pipes. A running Claude process continues to use its previous connections.

## Prepare and test

After building the Linux Rattle runtime and standalone AnTT checker, run from the repository root on a machine with the setup and its cached servers.

```sh
python3 ci/mcp_live.py .build/erp-native --prepare "$HOME/RattleOS/messy-erp"
python3 ci/mcp_live.py .build/erp-native
```

Choose a fresh output directory for each profile. The generator requires an exact match to the five built-in definitions and unique cached package paths. It does not install or update packages. Each profile contains machine-specific absolute paths. Regenerate on the target machine. The client reads mcp.json and starts one proxy per backend in turn. It lists each catalog, tries an unapproved argument tuple, and requests the filesystem server's allowed directories. It does not run an ERP query. The optional development flag `--host-projection` during preparation selects a Rust projection explicitly. There is no automatic fallback.

## What the gate checks

Each connection has its own kernel session and a one-hour grant, which it renews from the kernel for up to 59 hours. A revoked grant is never renewed. Discovery and protocol setup are separate from tool calls. Every tools/call passes through opcode 26 and a fresh AnTT check of its numeric decision. The proxy requires both a positive decision and successful journal and invocation transitions before sending the canonical call. It correlates replies and withholds an uncertain result. The local SQLite journal records a digest and phases 1 reserved, 2 dispatched, 3 completed, 4 denied or failed, 6 uncertain.

A policy entry is a tool's name with its exact arguments, or with `"*"` for any. The messy-erp policy allows only filesystem.list_allowed_directories with empty arguments, so writes, fetches and memory access are denied there. Setups made on the setup page start with the list in LAUNCHER.md. The kernel denies a request over 1 MiB. Route definitions are trusted local configuration. The checks validate the argument tuple against that policy. They do not authenticate a human, verify the cached package code, or isolate backend processes. The ring field represents a user process. The separate Linux snapshot sandbox does not cover these five servers. Same-user processes that can modify policy files or binaries are in the trust boundary. Do not give agents write access to the profile.

This limited stdio bridge supports initialization, tools/list, tools/call and ping. Streaming, bidirectional requests, unsolicited notifications and other RPC methods are unsupported. The AnTT decision checks establish a concrete specification equality for each call. A complete kernel compiler verdict remains a separate build requirement.

## Local startup and dashboard

The installed messy-erp start.sh launches the original model with `--strict-mcp-config --mcp-config` and the absolute path to .local/messy-erp/mcp.json. This limits that launch to the five configured MCP servers. Direct Claude launches in the messy-erp directory use the project .mcp.json, which contains the same five proxy entries. Claude may ask for project approval. The original direct configuration is backed up in .local/messy-erp/mcp.before-gateway.json. Keep the project file and startup profile synchronized when changing proxy paths. They reference the same routes.json policy and audit database. The project configuration applies to those five servers and does not exclude unrelated MCP sources. Claude's built-in tools use a different interface. Keep the local runtime, AnTT, server caches and profile in place. The previous startup script is saved as .local/messy-erp/start.before-gateway.sh.

The preview dashboard polls the local audit journal every second for the latest 32 calls. It shows names, start times and status. AnTT checks a numeric decision before it appears in the journal. The source label marks demonstration clients that set RATTLEOS_PROBE=1 as Demo. It shows Claude Code when the proxy parent process name is claude or claude.exe. Other callers appear as Gateway. It does not authenticate clients. Monitoring never forwards tool arguments or results to the browser. A cached or closed dashboard does not control the gateway. Start the dashboard with the rattleos-messy-erp-preview launch profile when needed.

## Approve one Git status request

Run this only when you intend to contact Claude Code and share the chosen repository's status with that session. Use an idle, resumable session. The command uses the signed-in account and can consume model usage. The setup must already have a five-proxy project profile matching the local profile at `.local/<setup name>/mcp.json`, an empty Git allowlist, and a Git backend bound to its repo directory. The Python interpreter must match the one used to create the profile.

```sh
python3 ci/git_status_once.py --setup "$SETUP_DIRECTORY" --session "$CLAUDE_SESSION_ID"
```

The supervisor resumes the specified Claude session with a temporary profile. Only the Git proxy gets the one-use approval mechanism. The client callback checks the resumed session ID, the connected Git server, the tool name and the exact repo_path before issuing the first approval. The second turn passes the same request through the client permission check again so the gateway must decide it independently.

The Git proxy checks the parent process ID, the digest of the canonical tool and arguments, and the 30-second deadline through the Rattle approval transition. It exclusively creates a spent marker before dispatch. The marker survives a proxy reconnect within that profile. Failure or uncertain delivery consumes the approval. The normal syscall gate and AnTT check still run on each request. Saved MCP profiles and the Git allowlist stay unchanged. This provides at most one dispatch per invocation. A new invocation is a new authorization.

The local supervisor, profile, clock, CLI and proxy are trusted. The parent PID is a local process check and does not authenticate the operator. The AnTT check covers the numeric admission decision. It does not prove the host-side file operations, Git server or Claude Code behavior.

### Observed verification

The live run on an ARM Mac used the Rust projection and standalone AnTT checker. The resumed session made both requests through a temporary Git proxy. The first returned a clean working tree. The second returned MCP error `-32003`. The dashboard displayed both as Claude Code calls.

| Request | Audit phases | Worker dispatches |
|---|---|---:|
| Exact Git status request | Reserved → dispatched → completed | 1 |
| Same request after consumption | Reserved → denied | 0 |

The repository includes the reusable supervisor and regression tests. Machine paths, call IDs, raw replies and the operator's journal stay local.
