# Changing Rattle OS

```sh
git clone https://github.com/abhinair7/RattleOS-Core.git
cd RattleOS-Core
python3 launch.py --home /tmp/try    # a separate company, so your own stays as it is
make check
```

Python 3.9 is enough for the desktop on an Apple silicon Mac. Changing the kernel needs Rust and the steps in [docs/KERNEL.md](docs/KERNEL.md).

## Test the optional services

The [Optional service tests](.github/workflows/optional-services.yml) job runs for pull requests and can also be started from Actions. It checks the server, factory, offsite backup and scale suites on a disposable Ubuntu runner. A skipped test fails this job.

The tests start temporary PostgreSQL databases and connect Grafana and OPC UA clients to local fixtures. Restic backs up a sample company to a temporary directory. The job needs no customer credentials or production endpoints. The separate Linux proof build still requires its own runner.

## Where things are

| Folder | What is in it |
|---|---|
| `engine/` | Databases, their exports and API, model training and its statistics, document search and the agent loop, in Rust. `make engine` builds and tests it |
| `launcher/starter/` | The files that a new app starts with |
| `launcher/page/` | One file for each app's screen. No build step: save and reload |
| `launcher/` | The server behind the desktop, one Python file for each part |
| `apps/` | Records, documents and the servers that a model may call. Every one is behind the gate |
| `infra/` | The gate, the key store and what installs other projects' tools |
| `kernel/` | The Rattle rules and their proofs |
| `examples/` | The gate and the kernel in front of a tool server, without the desktop |
| `tests/` | One file for each part, no test framework to install |

## Add a production tool

Add one entry to `TOOLS` in [`launcher/toolbox.py`](launcher/toolbox.py): its command, how it is installed, how a person signs in and what they can run. The screen follows by itself. Commands are fixed text. Nothing from the page may become part of one, except the folder.

## Add a connection

1. Add its server to `TOOLS` in [`infra/install.py`](infra/install.py), and a lock with hashes to `infra/locks/`.
2. Describe it in `READY` in [`launcher/connections.py`](launcher/connections.py). If using it can send anything to another computer, `remote` has to say so.
3. Test it through the real gate, as [`tests/test_factory.py`](tests/test_factory.py) does.

## Add an app

Write `launcher/page/NAME.js` with a function that returns its screen, load it in `launcher/desk.html`, and list it in `APPS` in `launcher/desk.js`. Its icon is a photograph in `art/icons/`. The shared pieces (tables, dialogs, buttons) are in `core.js` and `pieces.js`.

## Correct what somebody knows

Everything the experts know is in [`experts/`](experts), one file for each, in plain text. If you work in a field and something is wrong or missing, change the line under `notes` and say in the pull request where it can be looked up. The words that an expert would say to an AI are in [`launcher/craft.py`](launcher/craft.py): a weakness that anybody can see, the exact terms that fix it, and a check.

## Before a pull request

- `make check` passes, and a new behaviour has a test that fails without it.
- Text from records, models or servers reaches the page only as text, never as HTML.
- The words on screen say what a person can do, in plain language. Nothing claims more than was tested or proven.
- A change to the gate or to `kernel/` says which rule it touches.
