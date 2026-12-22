# RattleOS on macOS

Run these commands from the repository root on macOS 14 or later with the Xcode command line tools, Python 3 and the project's Rust toolchain installed.

```sh
make refs host models
bash desktop/build.sh
open dist/RattleOS.app
```

Keep the ad hoc signed development app in dist. It resolves its Python bridge and local evidence relative to the checkout. SwiftUI renders the windows directly. Core Image composites the hall's light layers in art when available.

- Gateway reads the selected setup's routes and audit journal. The bridge omits command lines, environment variables and tool arguments. Changing profiles only switches the view.
- Gate lab evaluates the Rattle decision through the host Rust projection and asks AnTT to check the concrete result. It never calls a tool or edits a grant.
- Proofs reads the same evidence as the live monitor. The GitHub collector runs separately. Check the commit and sample time before interpreting results.
- Machine and Processes display macOS hardware and foreground applications.
- Boot x86-64 VM starts a separate, offline QEMU instance after the [guest build](../vm/README.md). Its debug output goes to .build/vm/desktop.log.

The shell trusts the local checkout and installed tools. It does not need a running model, browser, HTTP server or cloud credentials.
