#!/usr/bin/env python3
"""Run one command for every system. See --help."""
import sys

from romtop.cli import main
from romtop.systems import SYSTEMS

HELP = """usage: all.py command [options]

Run one command for every system, for example:

  python3 all.py missing --top 100
  python3 all.py missing --top 100 -o json    one file per system
  python3 all.py duplicates
  python3 all.py check

The commands and options are the same as for one system: python3 snes.py --help
Options that name one folder or file (--src, --dst, --extra, -o with a file name) do not fit here.
"""


def run(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(HELP)
        return 0
    failed = []
    for name, system in SYSTEMS.items():
        print(f"\n=== {system.title} ===")
        try:
            main(name, argv)
        except SystemExit as e:
            if e.code == 2 or "-h" in argv or "--help" in argv:
                return e.code
            if e.code:
                failed.append(name)
                if isinstance(e.code, str):
                    print(e.code)
    if failed:
        print(f"\nNot finished: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(run(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
