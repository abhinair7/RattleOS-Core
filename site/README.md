# The page to try Mellobell in a browser

[Open it](https://abhinair7.github.io/RattleOS-Core/). It has a made-up company, and there is nothing to install.

It runs the same code as RattleOS, not a copy and not a recording. `company.py` stands in for the desk, because a browser has no other programs and no models. `build.py` packs what it needs, which is about 250 KB. `engine/` builds the engine's question reader from the same source for WebAssembly. Python for the browser is [Pyodide](https://pyodide.org), and `python.json` names each file with its fingerprint.

**What leaves the page:** nothing that is typed. The page may only load files from its own address, and the browser enforces that. GitHub serves the page and sees that it was opened, as with every page there.

**What it can't do here:** use an AI model, read your records, or change anything. The kernel isn't in it either, because nothing here needs a decision.

The workflow `Page` is started by hand. It asks the finished page every question that it offers, and publishes it only if each has an answer.
