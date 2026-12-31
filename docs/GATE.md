# The gate

<img src="gate.png" width="560" alt="Three rules in plain sentences, and four changes that an AI asked for. One is done and three are stopped, each with its reason.">

Rattle OS holds an AI to your rules with a small gate, which you can also use alone. It stands between any AI and the tools you connect to it over MCP, and needs no desktop, no model and no account. See it happen, in about a second:

```sh
git clone --depth 1 https://github.com/abhinair7/RattleOS-Core.git
cd RattleOS-Core
python3 examples/gate/try.py
```

An Apple silicon Mac needs only Python 3.9. Other computers build the kernel first, which needs Rust.

## On your own tools

**1. See what your AI could do today.** This asks the servers that Claude Code, Claude Desktop, Cursor or Windsurf already start what they can do, and calls none of their tools.

```console
$ python3 gate.py --look
shop, in Claude Code
  Delete   delete_everything
  Change   set_price
  Read     price

Of 3 tools, 1 can delete, 1 can change.
```

**2. Let it write your first rules.** The shop here is a small made-up one that comes with Rattle OS. Put your own server's command in its place. The decision is made, and each one says why. You only change what you disagree with. If a tool reads files, it is held to the folder you are in, and one that opens web addresses stays closed, because both can leak what you have.

```console
$ python3 gate.py --show rules.txt -- python3 examples/gate/shop.py
# Reading is allowed, because it changes nothing.
The assistant may read anything.

# Everything else is off until somebody needs it, because a mistake there costs money, data or trust.
# To allow one of these, change its limit to yours and take the # away:
# It may set the price by up to 10 percent.
```

**3. Try to break them.** It attacks your rules on your own tools, says what would still get through, and offers a sentence that was tried and stops it. No attempt reaches the server. This is what it says when somebody allowed `set_price` without a limit:

```console
$ python3 gate.py --try rules.txt -- python3 examples/gate/shop.py
Tried 7 ways to break these rules with 3 tools. 1 got through.

  set_price  any price, such as 1,000,000
             To stop it: It may set the price up to 100 each.
```

**4. Put it in front of the server.** In Claude Code, for example:

```sh
claude mcp add shop -- python3 "$PWD/gate.py" "$PWD/rules.txt" -- python3 "$PWD/examples/gate/shop.py"
```

## What you can rely on, and what not

- **No model reads the rules.** A sentence that could be taken in two ways starts nothing, and you are told which one and why.
- **What no sentence allows is refused**, and the AI isn't even shown those tools. “Never” is stronger than “may”, and also stops tools whose names don't say what they do.
- **Small steps don't add up to a large one.** A percentage counts from the first value of the day, and `up to 500 a day` counts everything together.
- **The kernel compares each amount with its limit**, by a decision rule that has a machine-checked proof. [Reading the sentence](../infra/plain.py) is tested and not proven, so `--show` tells you what it made of it.
- **Rules count once a person has looked at them.** If the file changes, or the server's program, or what it says about its tools, nothing starts until you ran `--show` again.
- **It keeps an AI away from what holds it.** No sentence lets it write to the rules, the gate, the folder of the server's program, or settings that start programs by themselves, such as `.mcp.json`, `.claude` and `.git`.
- **A server starts in an empty folder of its own**, so nothing that an AI wrote can slip into its program. Files and folders in its command are found as before. A project is named, as in `uv --directory /servers/shop run shop`.
- **It holds what passes through it.** An AI that also has a shell or another server can go around it. It believes what a server says about its own tools, and the server itself isn't locked in here. In the desktop it is. A tool that runs commands can do anything, so `--try` names it.
- **It is young.** It was tried with small servers of its own and not yet by a company. If you find a way around a sentence, [say so](https://github.com/abhinair7/RattleOS-Core/issues).

You can write: read, change, add, delete, send, pay or use, then what, then at most one limit: `by up to 10 percent`, `up to $500 a day`, `up to 500 each`, `between 10 and 20`, `only to hartwell.com and lumen.com`, `only in /work/reports`. A number is compared as the tool takes it, so for a tool that counts in cents, write `5000` for $50.
