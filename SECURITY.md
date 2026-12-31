# Security

Please don't open a public issue for a security problem. Use **Security**, then **Report a vulnerability**, on this repository's GitHub page. Say what an attacker needs, what they get, and how to repeat it.

Worth reporting above all: a tool call that skips the gate, private data that leaves without a yes, a page that can run a command, a key that ends up in a file, and an approval that does something other than it showed.

## What protects what

- The desktop listens only on this computer. A request without a key is refused before its contents are read. Opening Rattle OS gives the browser a key of its own, which lasts until it goes 90 days unused or you sign it out in Security. The key is never sent after that, and scripts can't read it. Rattle OS and the browser show each other that they have it, and the browser gets a pass that ends with this start. A program that takes Rattle OS's address while it is closed learns nothing that opens anything. A key counts only at the address where it was made. If such a program left a script in the browser, Rattle OS removes it at the first visit, signs out what was signed in since it started, and makes a new link. The window of the Mac app has a key that no browser ever gets.
- Keys are in the operating system's key store, never in a file.
- Each backup is opened and compared with the last clean one before it counts, and the records themselves within minutes of a change. Changes that the log has no entry for, a log that was swapped, a table, column or rule that is gone or new, rows that are gone or changed all at once, and text that looks encrypted wait for a person. The clean copy stays until then, and a yes counts only for the findings that were on the screen.
- Your records can be split between this computer and a USB stick, so that whoever has only one of them has noise. A checked proof covers the rule, for good random numbers. [What it rests on](docs/THREAT_MODEL.md#records-on-two-places).
- A call that changes something and gets no answer is never sent again by itself, so nothing is paid twice. The records say if it happened, or a person who looked. A checked proof covers the rule.
- A run counts as done only if every call was answered, every saved row reads back as it was meant, and its answer claims nothing that didn't happen.
- What was asked of an AI and what it answered isn't written to disk, unless you keep it.
- One switch keeps everything that AI does on this computer: no model elsewhere, no connection to another computer, no web page. The proven rule for private data then refuses each try for every app, and a connected program's cell ends at this computer. A file with these switches that can't be read counts as shut. Each model has its own switch, and all customers or all suppliers can stay here, also those still to come.
- Every change to a rule for AI is in the change log with the account that made it. If someone changed a rule in the files, the log says that it wasn't done through Rattle OS.
- Every AI tool call passes the gate. [The threat model](docs/THREAT_MODEL.md) lists what is outside it.
- A key runs out after 30 to 365 days. The kernel's permission ends with it.
- A customer or supplier that you keep here is left out of everything a model on another computer reads.
- A database that you move to a PostgreSQL server on another computer is reached over TLS with a certificate that is valid for its name, or not at all. The server has to prove that it knows the password (SCRAM), so an imitation gets nothing. The password goes to the engine through its input, and never into a file, an address or a log.
- Cloud models stop at the spending limit you set.
- The extension for the browser can read no website until you allow that one, in the browser's own question. There it looks at the large text field you are writing in, sends that text only to this computer, and never to a model. Its marks lie out of the page's reach, and only a real click of yours changes the text. Its key can only look things up, and never pay or leave.
- Each decision in the log is tied to the one before it, so a changed or missing one shows.
- A skill is read before it is used, and a changed one stops the setup.
- Installed servers have fixed versions and hashes. `infra/locks/flaws.json` says which known holes they had, and on which day. `python3 ci/flaws.py --fetch` asks again.

`tests/test_holes.py` tries twenty well-known kinds of attack, such as SQL injection, prompt injection and invented package names. They run before every release.

## Known gaps

A connected program runs with your rights. **Tools** run as you, outside the gate. The switch for what leaves binds AI, not a person: downloads and copies that you start go on, and so does a program that you start outside Rattle OS. There are no named people with roles yet, so whoever uses this account of the computer can change every rule, and the log names the account. There is no company sign-in, no OAuth for connections and no signed update. Reading a skill finds known tricks, not every trick. Once a database lives on a server, whoever manages that server can read and change it, and the gate can't see that. The checks of a backup don't show who only read the records, and someone who controls this computer can change the records and the copies beside them alike. Keep copies in another place that refuses deletions. A browser page that such a program shows at Rattle OS's address could use the key while it is open, but not take it along. Nobody outside this project has tried to break in yet. Only the newest version gets fixes.

### Credential checks before export

The release and offline kit builders check the bytes written to the application ZIP. They reject common credential patterns, private configuration files and unexpected links. An installed copy reuses its release file list when preparing an offline kit. This list limits accidental inclusion and is not a signed attestation.

Run `python3 ci/check.py leaks` to check project source locally. Review the files selected for release. Detection is pattern-based and cannot prove that a file is safe. It does not inspect Git history, external model files, supplied third-party tool archives or arbitrary encodings. If a real credential has been shared, revoke or rotate it at the provider before removing copies. Never paste a credential into an issue.
