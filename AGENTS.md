# Working on Rattle OS

Rattle OS is a layer between any AI and the work it is asked to do. It knows what a company has, how those things connect and what may be done to them, and a small kernel written in Rattle decides each action. It isn't a desktop, and it isn't a collection of tools.

People and coding agents both work in this folder. These rules are for all of them.

## What belongs here

- Every feature serves one of three parts: what the company has, the kernel's rules, or the way in from where people already work. A tool that would do as well on its own belongs in its own repository.
- Before you build something, write down who wants it, how often they would use it, what they do instead today, and why anyone would believe it. If an answer is weak, leave it out.
- It works fully without a model, an account or the internet. A model may make it better.
- Few things on a screen. Rattle OS decides and gives its reason in one line. It doesn't offer a list of options.

## Rules

1. Look at `git status` and recent file times before you write. A file that changed in the last few minutes and isn't yours is in use.
2. Commit only the files you changed, by name. Never `git add -A`, stash, reset or switch branches here.
3. `make check` passes before a commit. A new behavior has a test that fails without it.
4. Commit with a GitHub noreply address, never a private one.
5. Say "machine-checked proofs of its decision rules". Never say "formally verified".
6. Keep the kernel, its contracts and its proofs in `kernel/`, `proofs/` and `runtime/`. A change there, or in `infra/stdio_gate.py`, says which rule it touches and needs a fresh Linux proof run.
7. Nothing in the repository claims more than was measured.
8. When something goes wrong, first write the check that would have caught it, then clean up what it finds. Ways of writing that cost us go into `tests/test_patterns.py`.

## The look

- Pictures are photographs, or pass as them. Scenes: great scale, haze, one hard light, muted color, quiet space. Machines and parts: plain workshop light. No cartoons, no invented logos, no neon. `art/README.md` has the prompts.
- A window is one real object, or one photograph, that carries the data. It has one headline that gives the answer, one line under it and one main button. Everything else opens in a drawer. `standing()` and `question()` in `launcher/page/stage.js` do this, and `front` in `ledger()` does it for records. 3D objects are built in `launcher/three/` with the metals in `metal.js`.
- Working screens stay still and opaque: system font at normal width in five sizes and two weights, tabular figures, numbers to the right. No blur, glow, floating or stretched type. `launcher/desk.html` has the colors, dark and light.
- Color is only for what needs a person: orange means stopped, late, short or blocked. What is fine stays neutral. The word is always written too.
- Say only what was measured or proven, and name what isn't.
- The front of a window is a scene (`at.scene` in `launcher/page/stage.js`): the thing that needs somebody, as a photograph in the hall, with its name behind it as large as fits. One sentence in the book face says what to do. Its light is on while it runs. What is in the drawers is listed at the lower left, always in the same place. The pictures come from `art/stage/make.py`.

## What each part can rely on

- A setup called NAME has its profile in `.local/NAME/`: `mcp.json` for Claude Code, `routes.json` for the gate, `audit.sqlite` for the journal.
- An entry in a route's `allow` list is a tool's name and its exact arguments, or `"*"` for any arguments.
- `launcher.gateway.INSTALL` and `DEFAULTS` hold the built-in servers and what each may do at first.
- `launcher.policy.Policy.decide` returns the kernel's own answer for each tool.
