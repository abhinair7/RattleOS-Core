# Security

Please don't open a public issue for a security problem. Use **Security**, then **Report a vulnerability**, on this repository's GitHub page. Say what an attacker needs, what they get, and how to repeat it.

Worth reporting above all: a tool call that skips the gate, private data that leaves without a yes, a page that can run a command, a key that ends up in a file, and an approval that does something other than it showed.

## What protects what

- The desktop listens only on this computer, and needs a private link that changes at each start.
- Keys are in the operating system's key store, never in a file.
- Every AI tool call passes the gate. [The threat model](docs/THREAT_MODEL.md) lists what is outside it.
- Installed servers have fixed versions and hashes. `ci/scan.sh` checks them for known holes.

## Known gaps

A connected program runs with your rights. **Tools** run as you, outside the gate. There is no company sign-in, no OAuth for connections and no signed update. Only the newest version gets fixes.
