import argparse, json, secrets
from dataclasses import asdict
from .core import Port
from .fabric import discover, topology


def main():
    p = argparse.ArgumentParser(description="Read-only Rattle OS device inventory")
    p.add_argument("--kernel", default="bazel-bin/runtime/rattleos_runtime")
    p.add_argument("--minimum-bytes", type=int, default=1)
    opts = p.parse_args()
    port = Port(opts.kernel, secrets.randbits(62) + 1, 0)
    try:
        print(
            json.dumps(
                {
                    "backends": [asdict(d) for d in discover(port, opts.minimum_bytes)],
                    "topology": topology(),
                },
                indent=2,
            )
        )
    finally:
        port.close()


if __name__ == "__main__":
    main()
