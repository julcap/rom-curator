#!/usr/bin/env python3
"""Fill RomM with the best games of each system, and manage the collection. See --help."""
import argparse
import difflib
import sys
from pathlib import Path

from romtop import cli
from romtop.core import read_list
from romtop.systems import SYSTEMS

HELP = """usage: romtop.py [--system NAMES] [--skip NAMES] command [options]

Fill RomM with the best games of each system, and manage the collection.
Commands that move, copy or change games are a preview until you add --apply.

choosing systems (without these, a command runs for all systems):
  -s, --system NAMES   only these systems, in this order, separated by commas
  --skip NAMES         all systems except these
  systems              show the names of all systems, and which ones have their folders

examples:
  python3 romtop.py systems
  python3 romtop.py --system snes copy --top 100
  python3 romtop.py --system nes,snes,n64,wii copy --top 100 --apply
  python3 romtop.py sync --top 100               make RomM match the list, for every system that plays in it
  python3 romtop.py sync --top 100 --target all  also PS2, Wii and others that RomM can only store
  python3 romtop.py --system snes remove --title "Name of the game"
  python3 romtop.py --system snes favorites add "Name of the game"
  python3 romtop.py --system psx verify          find damaged and unknown games
  python3 romtop.py missing --top 100 -o json    one file per system
  python3 romtop.py --system nes,snes config set --prefer europe,usa   for these two only

more help:
  python3 romtop.py copy --help                  one command
  python3 romtop.py --system psx --help          only what makes sense for one system

These only work if you choose one system: --src, --dst, --extra, --keep, -o with a file name, and
favorites add and remove.
"""
ONE_SYSTEM = ("--src", "--dst", "--extra", "--keep")


def names(text):
    """Turn nes,snes into a list, and stop at a name that does not exist."""
    out = []
    for n in filter(None, (n.strip().lower() for n in text.split(","))):
        if n not in SYSTEMS:
            near = difflib.get_close_matches(n, SYSTEMS, 1)
            cli.fail(f"unknown system: {n}." + (f" Did you mean {near[0]}?" if near else "") +
                     f"\nKnown: {', '.join(SYSTEMS)}")
        if n not in out:
            out.append(n)
    if not out:
        cli.fail("--system and --skip need one or more names, such as nes,snes")
    return out


def choose(argv):
    """Take --system and --skip out of the command line. They can be anywhere in it."""
    only, skip, rest, args = [], [], [], list(argv)
    while args:
        a = args.pop(0)
        flag, _, value = a.partition("=")
        if flag not in ("-s", "--system", "--skip"):
            rest.append(a)
            continue
        if not value:
            if not args or args[0].startswith("-"):
                cli.fail(f"{flag} needs one or more names, such as nes,snes")
            value = args.pop(0)
        (skip if flag == "--skip" else only).extend(names(value))
    chosen = [n for n in dict.fromkeys(only or SYSTEMS) if n not in skip]
    if not chosen:
        cli.fail("no systems left, everything you chose is skipped too")
    return chosen, bool(only), bool(only or skip), rest


def not_playable(chosen, argv):
    """The systems that a copy for all systems leaves out, because the target cannot run them."""
    p = argparse.ArgumentParser(prog=f"{cli.SCRIPT} copy", add_help=False)
    p.add_argument("--target", "--for", choices=tuple(cli.TARGETS))
    given = p.parse_known_args(argv)[0].target
    if given in ("retroarch", "dosbox"):
        cli.fail(f"--target {given} needs --dst, so it is for one system at a time. "
                 f"For example: {cli.SCRIPT} --system {'dos' if given == 'dosbox' else 'snes'} copy --target {given} --dst ...")
    return [n for n in chosen if not SYSTEMS[n].browser
            and cli.target_of(cli.settings(SYSTEMS[n]), given) == "romm"]


def system_of_log(argv):
    """revert can see in the name of the log which system it is about."""
    name = next((a for a in argv[1:] if not a.startswith("-")), "")
    m = cli.LOG_NAME.match(Path(name).stem)
    return [m[2]] if m and m[2] in SYSTEMS else None


def show_systems(chosen):
    """The names for --system and --skip."""
    def there(find, system, conf, key):
        try:
            return "yes" if find(system, conf.get(key), conf).is_dir() else "no"
        except PermissionError:
            return "no access"
        except (SystemExit, OSError):
            return "no"

    print(f"{'name':<14}{'system':<32}{'games on list':<15}{'in collection':<15}{'in RomM':<11}plays in browser")
    for n in chosen:
        system, conf = SYSTEMS[n], cli.settings(SYSTEMS[n])
        count = len(read_list(Path(cli.ROOT) / "lists" / f"{n}.txt"))
        print(f"{n:<14}{system.title:<32}{count:<15}{there(cli.find_src, system, conf, 'src'):<15}"
              f"{there(cli.find_dst, system, conf, 'dst'):<11}{'yes' if system.browser else 'no'}")
    print(f"\n{len(chosen)} systems. in collection and in RomM say if the folder of the system was found.\n"
          "plays in browser says if RomM can play it. If not, copy without --system leaves it out, see --target.")
    return 0


def all_favorites(chosen):
    found = [n for n in chosen if cli.favorites(SYSTEMS[n])]
    for n in found:
        print(f"\n=== {SYSTEMS[n].title} ===")
        try:
            cli.main(n, ["favorites", "list"])
        except SystemExit:
            pass
    if not found:
        print(f'No favorites yet. Add one: python3 {cli.SCRIPT} --system {chosen[0]} favorites add "Name of the game"')
    return 0


def one_system_only(argv):
    """What in this command line belongs to one system, if anything."""
    if argv[0] == "favorites" and argv[1:2] != ["list"]:
        return "favorites " + " ".join(argv[1:2])
    for i, a in enumerate(argv):
        flag, _, value = a.partition("=")
        # argparse also accepts the beginning of an option, such as --sr for --src
        if len(flag) > 3 and any(o.startswith(flag) for o in ONE_SYSTEM):
            return flag
        if flag in ("-o", "--output"):
            value = value or (argv[i + 1] if i + 1 < len(argv) else "")
            if "." in value:
                return f"{flag} with a file name"
    return None


def run(argv):
    chosen, named, picked, argv = choose(argv)
    cli.begin()
    if argv and argv[0] == "revert" and not named:
        chosen = system_of_log(argv) or chosen
        named = len(chosen) == 1
        if not named and "-h" not in argv and "--help" not in argv:
            cli.fail(f"give the name of a log. To see them: python3 {cli.SCRIPT} logs")
    if len(chosen) == 1 and named and argv and argv[0] != "systems":
        cli.main(chosen[0], argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(HELP if not named or not argv else
              f"usage: romtop.py --system {','.join(chosen)} command [options]\n\n"
              "Only what makes sense for these systems. For one command: add its name before --help.\n")
        print(cli.overview(chosen, ONE_SYSTEM if len(chosen) > 1 else ()))
        return 0
    if argv[0] == "systems":
        return show_systems(chosen)
    if argv[0] == "config" and not picked:
        cli.config_all(argv[1:])
    asks_help = "-h" in argv or "--help" in argv
    if argv[0] == "favorites" and argv[1:] == ["list"]:
        return all_favorites(chosen)
    if argv[0] == "logs" and not asks_help:
        return cli.show_logs(chosen, argv[1] if len(argv) > 1 else None)
    able = [n for n in chosen if argv[0] not in cli.COMMANDS or argv[0] in cli.commands_of(SYSTEMS[n])]
    if not able:
        cli.fail(cli.why_not(SYSTEMS[chosen[0]], argv[0]))
    if asks_help and argv[0] in cli.COMMANDS:
        about = cli.only_for(able, chosen)
        if about:
            print(about[0].upper() + about[1:] + "\n")
    single = one_system_only(argv)
    if single and len(chosen) > 1 and not asks_help and argv[0] != "config":
        cli.fail(f"{single} is for one system. Choose it, for example: romtop.py --system {chosen[0]} {argv[0]} ...")
    if single and len(chosen) > 1 and argv[0] == "config" and not asks_help:
        cli.fail(f"{single} is different for each system, so set it for one system at a time")

    left_out = [] if named or asks_help or argv[0] not in ("copy", "sync") else not_playable(chosen, argv[1:])
    chosen = [n for n in chosen if n not in left_out]
    done, failed, without = [], [], []
    for name in chosen:
        system = SYSTEMS[name]
        if argv[0] in cli.COMMANDS and argv[0] not in cli.commands_of(system):
            without.append(name)
            continue
        if not asks_help:
            print(f"\n=== {system.title} ===", flush=True)
        try:
            cli.main(name, argv, cli.SCRIPT if asks_help else None)
        except SystemExit as e:
            if e.code == 2 or asks_help or (isinstance(e.code, str) and "Stopped" in e.code):
                if isinstance(e.code, str):
                    print(e.code)
                    return 1
                return e.code
            if e.code and not (argv[0] == "search" and e.code == 1):  # 1: nothing found
                failed.append(name)
                if isinstance(e.code, str):
                    print(e.code)
            else:
                done.append(name)
    print(f"\n=== {argv[0]}: {len(done)} of {len(chosen)} systems done ===")
    for what, (games, size) in cli.TOTALS.items():
        print(f"In total {what}: {games} games, {cli.gb(size)}")
    if left_out:
        print(f"Left out, because RomM cannot play them in the browser: {', '.join(left_out)}\n"
              "To copy them too, add --target all, or choose them with --system.")
    if failed:
        print(f"Not finished: {', '.join(failed)}")
    if without and picked:
        print(f"Skipped, because {argv[0]} is not for them: {', '.join(without)}")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(run(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
    except BrokenPipeError:
        sys.stderr.close()
