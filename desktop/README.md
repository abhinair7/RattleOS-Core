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

Choose Factory desktop to open the shared business UI in WebKit. Choose System or press Command-comma to open the native SwiftUI tools and VM launcher. The solver ranks approaches locally from fixed rules. The account panel checks tools on the restricted system path, which can omit Homebrew installations. System controls can change real host settings when selected. The child server binds an ephemeral loopback port, returns a private URL through an anonymous pipe and stops on pipe closure. The window uses temporary browser storage and limits navigation to this origin. Manual setup of company records, import and direct record operations are available. These are user operations outside MCP policy enforcement. The native wrapper exposes no model providers and refuses assistant requests, grant changes, sign-in and server setup writes. Use only trusted local records and imports. Company data stays under ~/RattleOS/company.

Run `python3 desktop/test_workspace.py` with the full business launcher present to check initialization with sample records under a disposable home, authorization, disabled model routes and shutdown.
