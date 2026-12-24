#!/usr/bin/env python3
"""Run one command for every system. See --help."""
import sys

from romtop.cli import COMMANDS, commands_of, config_all, main, overview
from romtop.systems import SYSTEMS

HELP = """usage: all.py command [options]

Run one command for every system, for example:

  python3 all.py missing --top 100
  python3 all.py missing --top 100 -o json    one file per system
  python3 all.py duplicates
  python3 all.py check
  python3 all.py config view                  the settings that all systems share

Options that name the folder or file of one system do not fit here: --src, --dst, --extra, --keep
and -o with a file name. Use the script of the system for those, and for revert.
"""
ONE_SYSTEM = ("--src", "--dst", "--extra", "--keep")


def run(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(HELP)
        print(overview(ONE_SYSTEM))
        return 0
    if argv[0] == "config":
        config_all(argv[1:])
    failed = []
    for name, system in SYSTEMS.items():
        if argv[0] in COMMANDS and argv[0] not in commands_of(system):
            continue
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
