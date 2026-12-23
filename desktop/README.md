# RattleOS on macOS

Run these commands from the repository root on macOS 14 or later with the Xcode command line tools, Python 3 and the project's Rust toolchain installed.

```sh
make refs host models
bash desktop/build.sh
open dist/RattleOS.app
```

Keep the ad hoc signed development app in dist. It resolves its Python bridge and local evidence relative to the checkout. SwiftUI renders the windows directly. The shell shares art/hall.jpg with the company desktop when available.

- Gateway reads the selected setup's routes and audit journal. The bridge omits command lines, environment variables and tool arguments. Changing profiles only switches the view.
- Gate lab evaluates the Rattle decision through the host Rust projection and asks AnTT to check the concrete result. It never calls a tool or edits a grant.
- Proofs reads the same evidence as the live monitor. The GitHub collector runs separately. Check the commit and sample time before interpreting results.
- Machine and Processes display macOS hardware and foreground applications.
- Boot x86-64 VM starts a separate, offline QEMU instance after the [guest build](../vm/README.md). Its debug output goes to .build/vm/desktop.log.

The shell trusts the local checkout and installed tools. It does not need a running model, browser, HTTP server or cloud credentials.

## Engineering studio

Open [Workflow Lab](../docs/WORKFLOW_LAB.md) to compare a model and its adapter on synthetic profiles. The [industry notes](../docs/INDUSTRIES.md) explain the choice of workloads. **Build hardware** has a [local idea compiler](../docs/ENGINEERING.md) and standalone **3D inspection** accepts binary STL. Each local workflow has its own dependencies. Building the Mac shell alone does not install models or KiCad.

## Company apps

The first window is RattleOS itself, with everything that it has in a browser: the Assistant, agents, connections and models. The window starts the server, which ends with it, and shows why if that fails. If RattleOS is already open in a browser, the window joins it. The second window is the Engineering studio, and Command-comma opens the native tools and the VM launcher. The server listens on loopback only and hands its key over through an anonymous pipe. The window keeps no key and stays on this address. Other links open in your browser. Company data stays under ~/RattleOS/company.

Run `python3 desktop/test_workspace.py` with the full business launcher present to check it with sample records in a disposable home: access, answers without a model, changes with a yes, and shutdown.
