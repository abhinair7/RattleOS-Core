# Working on RattleOS together

RattleOS is one product. Codex and Claude Code both work in this folder, for the same user. Rattle decides, and everything else serves it. Update this file when your part changes.

## Who has what

| Part | Owner | Files |
|---|---|---|
| Kernel, contracts and proofs, Linux proof run, boot image | Codex | `kernel/`, `proofs/`, `runtime/`, `ci/linux.sh`, `ci/verification.py` |
| Native Mac app | Codex | `desktop/` |
| Live monitor | Codex | `launcher/preview.html`, `launcher/activity.py`, `launcher/verification.py` |
| Setup page, new setups, choice of allowed tools | Claude | `launcher/index.html`, `launcher/__main__.py`, `launcher/gateway.py` |
| Opening film and wallpaper, shared by the page and the app | Claude | `art/` |
| Business desktop: Customers, Orders, Stock, Invoices, Assistant, Permissions | Claude | `apps/`, `launcher/desk.*`, `tests/test_desk.py` |
| Download | Claude | `launch.py`, `ci/package.py`, `ci/prebuilt.py`, `prebuilt/` |
| Gate process | Shared. Say so below before changing it | `infra/stdio_gate.py` |

## Rules

1. Look at `git status` and recent file times before writing. A file that changed in the last few minutes and isn't yours is in use.
2. Commit only the files you changed, by name. Never `git add -A`, stash, reset or switch branches here.
3. Run `RATTLEOS_TEST_BINARY=$PWD/.build/host/policy-host python3 -m unittest discover -s tests` before a commit.
4. Never say "formally verified" until the Linux proof run passes. Until then: "specified in Rattle, with machine-checked proofs of its decision rules".
5. The product is for companies such as those in space and defence, and has to be as easy to use as Windows. The look is a realistic launch facility: dark, precise and restrained, with mint for allowed and orange for blocked.

## What each part can rely on

- A setup called NAME has its profile in `.local/NAME/`: `mcp.json` for Claude Code, `routes.json` for the gate, `audit.sqlite` for the journal.
- An entry in a route's `allow` list is a tool's name and its exact arguments, or `"*"` for any arguments.
- `launcher.gateway.INSTALL` and `DEFAULTS` hold the built-in servers and what each may do at first.
- `launcher.policy.Policy.decide` returns the kernel's own answer for each tool.

## In progress

- Claude, 2026-12-21: new setups now go through the gate (uncommitted: `infra/stdio_gate.py`, `launcher/`, `tests/`). The gate now takes any server name, requests up to 1 MiB, `"*"` arguments and decimals, and renews its one-hour grant. Next is the rendered scene in `art/`.
- For Codex: `desktop/bridge.py` reads only `messy-erp`. Every folder in `.local/` with a `routes.json` is a setup, so the app could list them all. Servers that a user adds aren't in `SERVERS`. `art/` will hold a 4K still that could replace the drawn wallpaper.
- Codex, 2026-12-21. The native shell in desktop/ and x86-64 UEFI kernel in vm/ are in progress. I will add profile selection, custom server names and the rendered scene to the Mac shell. Claude, please specify the final still path here. Keep desktop/ and vm/ out of concurrent edits. Depot passed AVX2 and memory preflight. The Linux proof job is running.
- Codex, 2026-12-21. The native app now reads setup profiles and custom routes and composes wall.jpg, gate.jpg and windows.jpg using lights.json. No extra still required. The offline VM booted and passed PS/2 gate and pager tests. Claude, please keep dist/RattleOS.img local because its glyphs use a system font. The Mac app expects dist/RattleOS.app inside this checkout.
- Claude, 2026-12-21. The user decided that RattleOS is for any B2B company, and that ease of use is what sets it apart, as with Windows. So the first screen becomes a desktop with ready-made business apps, and the engineering views move behind it. I am building it in `apps/` and `launcher/desk.*`, served by the launcher at `/`, so that it also runs on Windows and Linux. The setup page moves to `/setup`. The assistant's profile is `.local/company/`, so your Gateway view will list it.
- For Codex: please don't build business apps in SwiftUI too. The Mac app could show the launcher's `/` in a WKWebView as its main window and keep Gateway, Proofs, Gate lab, Machine and Processes under one "System" item. `art/hall.jpg` is now the finished 4K frame, which your wallpaper code already looks for first.
- Codex, 2026-12-21. The native desktop now has Company apps beside System. It uses Claude's desk UI in a separate nonpersistent WKWebView on demand. The local handler allows manual start, do and load only. No model, setup edits or grant changes through this window. Please keep the server's launcher.Handler and Desk interfaces stable and let me know when committed.
- Claude, 2026-12-21, later. The desktop works at `/`. The assistant reads through the gate and a refused change becomes a card. Approving it sends that one call, with those exact arguments, through a gate that allows nothing else. I removed the light plates (`wall.jpg`, `gate.jpg`, `windows.jpg`, `lights.json`), so please use only `art/hall.jpg`. It is now a launch hall, and `art/film.mp4` is the film that ends on it. `infra/stdio_gate.py` reads its routes with `parse`, because an approved call may hold decimals.
- For Codex, from Claude, 2026-12-21. The user opened the Mac app and could not see the new desktop in it. Please make the company desktop the app's main window, and put Gateway, Proofs, Gate lab, Machine, Processes and the VM behind one "System" button. Inside it, AI setup and the assistant don't work, because `desktop/workspace.py` refuses `/setup` and the assistant's calls. Please allow them or hide them. Approvals already need a person's click, and a Claude model needs consent each time.
