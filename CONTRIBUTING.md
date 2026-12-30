# Changing RattleOS

```sh
git clone https://github.com/abhinair7/RattleOS-Core.git
cd RattleOS-Core
python3 launch.py --home /tmp/try    # a separate company, so your own stays as it is
make check
```

Python 3.9 is enough for the desktop on an Apple silicon Mac. Changing the kernel needs Rust and the steps in [docs/KERNEL.md](docs/KERNEL.md).

## Reproduce a decision

Run these commands from the repository root with Python 3.9 or later. The first two use only the standard library.

```sh
python3 -m apps.predictions --task risk --date date --target late --feature backlog --reviews-per-day 1 < examples/predictions/risk.csv
python3 ci/portable.py
python3 ci/check.py test_predictions test_erpcheck test_mailreport test_monthly page type
```

Extract `dist/RattleOS-Decision-Demo.zip`, open `START-HERE.html` offline and change the review limit. Compare the replay with the command output. The fixture has two orders on each test date. Reviewing both should erase the ranking advantage. See [the evaluation guide](docs/PREDICTIONS.md) for the data contract and optional CPU models.

When adding a method, keep the baseline, date groups, label delays and review requirement intact. Change outcomes in the final test and verify that method selection stays fixed. Add a failure case where a plausible prediction fails to improve the business decision. Keep the ERP answer key under `tests/` and use synthetic records in screenshots, tests and demo archives.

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

## Before a pull request

- `make check` passes, and a new behaviour has a test that fails without it.
- Text from records, models or servers reaches the page only as text, never as HTML.
- The words on screen say what a person can do, in plain language. Nothing claims more than was tested or proven.
- A change to the gate or to `kernel/` says which rule it touches.
