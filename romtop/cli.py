"""The command line shared by all systems. Everything is a preview until you add --apply."""
import argparse
import configparser
import csv
import difflib
import json
import os
import re
import shutil
import sys
import textwrap
import time
from collections import Counter
from pathlib import Path

from . import collection as col
from . import config as cfg
from . import core
from . import convert as conv
from . import dos
from . import tools
from . import verify as ver
from .config import IN_COLLECTION, IN_DESTINATION
from .systems import ARCHIVES, SYSTEMS, System

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ROOT / "folders.ini"
SCRIPT = "romtop.py"
PRUNE_TOP = 400
TARGETS = {
    "romm": "RomM, to play in the browser",
    "all": "RomM, also for systems that it can only store",
    "retroarch": "RetroArch",
    "dosbox": "DOSBox",
}
DEFAULTS = {
    "collection": "/mnt/emulators/Collection",
    "layout": "Games/{region}",
    "rom_destination": "/srv/nfs/romm/library/roms",
    "target": "romm",
    "removed": "/srv/nfs/romm/removed",
    "to_delete": "/mnt/emulators/_to_delete",
    "owner": "1000:1000",
    "keep_free": "20",
    "prefer": "usa,world,europe,uk,australia,canada,unknown,japan",
}


def fail(message):
    sys.exit(f"Error: {message}")


# What a run for more systems adds up to, and the space that its preview already gave away on each disk.
TOTALS, PLANNED = {}, Counter()


def begin():
    TOTALS.clear()
    PLANNED.clear()


def add_up(what, games, size):
    n, b = TOTALS.get(what, (0, 0))
    TOTALS[what] = (n + games, b + size)


def give_back(*paths):
    """Files that sudo makes next to the scripts belong to the owner of the scripts."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        home = ROOT.stat()
        for p in paths:
            if p.exists():
                os.chown(p, home.st_uid, home.st_gid)


def script_for(system):
    return f"{SCRIPT} --system {system.name}"


def target_of(conf, given=None):
    target = (given or conf["target"]).strip().lower() or DEFAULTS["target"]
    if target not in ("romm", "all") and not given:
        fail(f"cannot use target = {target} in config.ini. It can be romm or all.")
    return target


def how_many(text):
    """For --top: a number, or all."""
    if text.strip().lower() == "all":
        return sys.maxsize
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text} is not a number. Use for example 100, or all") from None


def gb(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.1f} MB"


def settings(system: System):
    conf = configparser.ConfigParser(defaults=DEFAULTS, interpolation=None)
    if not conf.read(FOLDERS, encoding="utf-8"):
        fail(f"file not found: {FOLDERS}")
    try:
        conf.read_dict(cfg.read(ROOT / "config.ini"))
    except configparser.Error as e:
        fail(f"config.ini has a mistake: {e}")
    for section in (IN_COLLECTION, IN_DESTINATION):
        for name in set(conf[section]) - set(conf.defaults()) - set(SYSTEMS):
            fail(f"unknown system in [{section}]: {name}. Known: {', '.join(SYSTEMS)}")
    if not conf.has_section(system.name):
        conf.add_section(system.name)
    return conf[system.name]


class Help(argparse.ArgumentDefaultsHelpFormatter):
    """Show default values, but only where they say something."""

    def _get_help_string(self, action):
        if action.default in (None, False):
            return action.help
        return super()._get_help_string(action)


# Options whose own help differs per command, described once for the overview.
OVERVIEW = {
    "--apply": "really do it (without this it is a preview)",
    "--title": "only this game, repeat it for more games",
    "--top": "how many games of the list to use, or all. Your favorites always come on top of that",
    "--to-delete": "where the originals or extra copies are moved to",
    "--removed": "where games go that leave RomM, and where undo takes them from",
}


def all_options(commands, leave_out=()):
    """Every option once, with the commands that take it. Built from the parsers, so it is always complete."""
    found = {}
    for name, c in commands.items():
        for act in c._actions:
            flag = act.option_strings[-1] if act.option_strings else act.dest
            if flag == "--help" or flag in leave_out or act.help == argparse.SUPPRESS:
                continue
            found.setdefault(flag, []).append((name, act))
    lines = []
    for flag, uses in found.items():
        act = uses[0][1]
        value = " ".join(filter(None, [", ".join(act.option_strings) or flag,
                                       "" if act.nargs == 0 or not act.option_strings else
                                       "{" + ",".join(act.choices) + "}" if act.choices else act.metavar]))
        text = OVERVIEW.get(flag, act.help).replace("%%", "%")
        for command in commands:
            text = text.replace(f"_{command}.txt", "_<command>.txt")
        text += default_text(dict(uses))
        lines.append(f"  {value}")
        lines += textwrap.wrap(text, 78, initial_indent=" " * 6, subsequent_indent=" " * 6, break_on_hyphens=False)
        lines.append(f"      used by: {', '.join(n for n, _ in uses)}")
    return "\n".join(lines)


def config_help(system):
    return "\n".join(f"  {cfg.flag(n) + ' ' + value:<29} {text}"
                     for n, value, text, shared in cfg.SETTINGS if system or shared)


def config_parser(c, script, system):
    """view, set and unset. Without a system they are about the settings that all systems share."""
    who = f"{system.title} only" if system else "all systems"
    c.formatter_class = argparse.RawDescriptionHelpFormatter
    c.description = (f"Show or change the settings in config.ini, for {who}.\n"
                     "set and unset change the file right away. Comments in it are kept.")
    sample = "--src Nintendo/SNES/Games --prefer europe,usa" if system else "--collection /mnt/nas/Collection"
    c.epilog = (f"settings for set (for unset, give the option without a value):\n{config_help(system)}\n\n"
                f"examples:\n"
                f"  python3 {script} config\n"
                f"  python3 {script} config set {sample}\n"
                f"  python3 {script} config unset --prefer\n\n"
                + (f"To change a setting for all systems: python3 {SCRIPT} config set --help" if system else
                   f"To change a setting for one system, choose it: python3 {SCRIPT} --system snes config set --help"))
    c.set_defaults(action="view")
    sub = c.add_subparsers(dest="action", metavar="action")
    sub.add_parser("view", help="show the settings and where they come from (also without an action)",
                   description="Show the settings and where they come from.")
    for action, text in (("set", "change one or more settings"),
                         ("unset", "remove settings, so that the shared or built in value is used again")):
        s = sub.add_parser(action, help=text, description=f"{text[0].upper()}{text[1:]}, for {who}.")
        for name, value, about, shared in cfg.SETTINGS:
            if system or shared:
                kind = {"metavar": value} if action == "set" else {"action": "store_true"}
                s.add_argument(cfg.flag(name), dest=name, help=about, **kind)


def valid(name, value, conf):
    """Refuse values that could never work."""
    value = value.strip()
    if not value or "\n" in value:
        fail(f"{cfg.flag(name)} needs a value. To remove a setting, use config unset.")
    if name in ("collection", "rom_destination", "removed", "to_delete"):
        value = os.path.expanduser(value)
        if not os.path.isabs(value):
            fail(f"{cfg.flag(name)} has to be a full path, starting with /")
    elif name == "owner" and not re.fullmatch(r"\d+:\d+", value):
        fail("--owner has to look like 1000:1000")
    elif name == "keep_free":
        try:
            ok = 0 <= float(value) < 100
        except ValueError:
            ok = False
        if not ok:
            fail("--keep-free has to be a number from 0 to 99")
    elif name == "prefer":
        for r in value.split(","):
            if r.strip().lower() not in {*core.REGIONS, "unknown"}:
                fail(f"unknown region: {r.strip()}. Known: {', '.join(core.REGIONS)}, unknown")
    elif name == "target":
        value = value.lower()
        if value not in ("romm", "all"):
            fail("--target can be romm or all here. For another one, use: copy --target")
    elif name == "layout":
        layout({"layout": value})
    elif name.endswith("_folders") and ("/" in value or not value.replace(",", "").strip()):
        fail(f"{cfg.flag(name)} takes names, not paths. For a path, use --src or --dst.")
    return value


def config(system, a, conf):
    file, name = ROOT / "config.ini", system.name if system else None
    own = cfg.read(file)
    usable = [s[0] for s in cfg.SETTINGS if system or s[3]]
    if a.action in (None, "view"):
        return config_view(system, conf, own, usable, file)

    chosen = {n: getattr(a, n) for n in usable if getattr(a, n) not in (None, False)}
    if not chosen:
        fail(f"nothing to {a.action}. Give one or more settings, for example "
             f"config {a.action} --prefer" + (" europe,usa" if a.action == "set" else ""))
    changes = {}
    for n, value in chosen.items():
        section, key = cfg.place(n, name)
        old = own.get(section, key, fallback=None)
        new = valid(n, value, conf) if a.action == "set" else None
        if old == new:
            print(f"{n}: " + ("already set to " + new if new else "was not set") + f" in [{section}]")
            continue
        changes[section, key] = new
        print(f"{n} in [{section}]: {old if old is not None else '(not set)'} -> {new if new is not None else '(not set)'}")
    if changes:
        try:
            cfg.write(file, changes)
        except (ValueError, configparser.Error) as e:
            fail(e)
        except PermissionError:
            fail(f"your user may not change {file}")
        print(f"Saved in {file}")
    if not system:
        for n in chosen:
            other = [s for s in SYSTEMS if own.has_option(s, n)]
            if other:
                print(f"Note: these systems keep their own {n}: {', '.join(other)}")
    elif changes:
        now = settings(system)
        for n, find in (("src", find_src), ("dst", find_dst)):
            if chosen.get(n) and a.action == "set":
                base = now["collection" if n == "src" else "rom_destination"]
                path = inside(base, now[n])
                if not path.is_dir():
                    print(f"Note: this folder does not exist here: {path}")
    return 0


def config_view(system, conf, own, usable, file):
    title = system.title if system else "all systems"
    print(f"Settings for {title}")
    print(f"File: {file}" + ("" if file.is_file() else " (does not exist yet, config set creates it)") + "\n")
    for old, new in cfg.old_names(file):
        print(f"Note: {old} in this file is the old name of {new}. It still works.\n")
    rows = []
    for n in usable:
        section, key = cfg.place(n, system.name if system else None)
        value = conf.parser[section].get(key) if n.endswith("_folders") else conf.get(n)
        if own.has_option(section, key):
            origin = f"config.ini [{section}]"
        elif own.has_option("DEFAULT", n):
            origin = "config.ini [DEFAULT]"
        elif n.endswith("_folders"):
            origin = "folders.ini"
        elif value is None:
            value, origin = "(found by itself)", ""
        else:
            origin = "built in"
        rows.append((n, value, origin))
    wide = max(len(v) for _, v, _ in rows if len(v) <= 60)
    for n, value, origin in rows:
        print(f"  {n:<19} {value:<{wide}}  {origin}".rstrip())
    if system:
        print("\nFolders used:")
        for label, find, key in (("collection", find_src, "src"), ("destination", find_dst, "dst")):
            try:
                path = find(system, conf.get(key), conf)
                print(f"  {label:<11} {path}" + ("" if path.is_dir() else "  (does not exist yet)"))
            except (SystemExit, OSError) as e:
                print(f"  {label:<11} {str(e).replace('Error: ', '').splitlines()[0]}")
    else:
        for s in SYSTEMS:
            if own.has_section(s) and own.options(s):
                print(f"\n{s} has its own: {', '.join(own.options(s))}")
    return 0


def config_all(argv):
    p = argparse.ArgumentParser(prog="romtop.py config")
    config_parser(p, "romtop.py", None)
    a = p.parse_args(argv)
    try:
        # A name that no section has, so only the shared settings count.
        conf = settings(next(iter(SYSTEMS.values()))).parser
        conf.remove_section("shared")
        conf.add_section("shared")
        sys.exit(config(None, a, conf["shared"]))
    except OSError as e:
        fail(e)


GROUPS = (
    ("fill RomM", ("copy", "sync", "prune", "remove", "undo", "favorites")),
    ("look around", ("list", "missing", "search")),
    ("look after the collection", ("verify", "check", "duplicates", "organize", "zip", "convert", "pack")),
    ("go back", ("logs", "revert")),
    ("settings", ("config",)),
)


def commands_of(system):
    """The commands that make sense for a system."""
    out = {"copy", "sync", "prune", "remove", "undo", "favorites", "list", "missing", "search", "logs", "revert", "config"}
    if system.ids != "title":
        out.add("verify")
    if system.zip or system.packed:
        out.add("zip")
    if system.convert:
        out.add("convert")
    if system.packed:
        out.add("pack")
    elif not system.codes:
        out |= {"duplicates", "organize", "check"}
    return out


def why_not(system, command):
    """Why a system does not have a command."""
    if command == "zip":
        why = "an emulator would have to unpack the whole game each time it starts" if not system.codes else \
            "these games are zipped already"
        why += ". Use convert to make them smaller" if system.convert else ""
    elif command == "convert":
        why = "cartridge games are small already. Use zip for them" if system.zip else \
            "these files are already in the form that the emulator needs" if system.codes or system.packed or \
            system.ids == "title" else "there is no smaller form that every player of these games can read"
    elif command == "verify":
        why = "there are no public checksums for these files"
    elif command == "pack":
        why = "only DOS games have to be packed"
    else:
        why = "each set belongs to one version of the emulator, so the files stay as they are" if system.codes else \
            "DOS games have no regions or discs"
    others = [s.name for s in SYSTEMS.values() if command in commands_of(s)]
    where = f"It is for: {', '.join(others)}" if len(others) <= 12 else f"To see what is: python3 {SCRIPT} --system {system.name} --help"
    return f"{command} is not for {system.title}: {why}.\n{where}"


def only_for(some, everyone):
    """Which of the chosen systems something is for, in the shortest way."""
    some, rest = [n for n in everyone if n in some], [n for n in everyone if n not in some]
    if not rest:
        return ""
    return f"not for: {', '.join(rest)}" if len(rest) < len(some) else f"only for: {', '.join(some)}"


def overview(names, leave_out=()):
    """The commands and options for some systems, and which systems have them. Built from the parsers."""
    commands, options = {}, {}
    for n in names:
        system = SYSTEMS[n]
        conf = settings(system)
        conf["src"] = conf["dst"] = ""
        sub = parser(system, conf, SCRIPT)._subparsers._group_actions[0]
        for x in sub._choices_actions:
            commands.setdefault(x.dest, (x.help, set()))[1].add(n)
        for command, c in sub.choices.items():
            if command in ("config", "favorites", "logs", "revert"):
                continue
            for act in c._actions:
                if act.option_strings and act.dest != "help" and act.help != argparse.SUPPRESS \
                        and act.option_strings[-1] not in leave_out:
                    options.setdefault(act.option_strings[-1], {}).setdefault(command, (act, set()))[1].add(n)

    def wrapped(text, indent):
        return textwrap.wrap(text, 96, initial_indent=indent, subsequent_indent=indent, break_on_hyphens=False)

    lines = []
    for title, group in GROUPS:
        group = [c for c in group if c in commands]
        if group:
            lines.append(f"{title}:")
        for c in group:
            text, have = commands[c]
            forms = sorted({SYSTEMS[n].convert for n in have} - {""})
            if c == "convert":
                text = text.replace("chd or rvz", " or ".join(forms))
            lines.append(f"  {c:<11} {text}")
            lines += wrapped(only_for(have, names), " " * 14) if only_for(have, names) else []
        lines += [""] if group else []
    lines.append("options, and the commands that take them:")
    for flag, uses in options.items():
        act = next(iter(uses.values()))[0]
        value = "{" + ",".join(act.choices) + "}" if act.choices else act.metavar or ""
        lines.append(f"  {', '.join(act.option_strings)}" + (f" {value}" if act.nargs != 0 and value else ""))
        text = "write one file per system: txt, json or csv makes <system>_<command>.txt and so on" \
            if act.dest == "output" else OVERVIEW.get(flag, act.help)
        lines += wrapped(text.replace("%%", "%") + default_text({c: a for c, (a, _) in uses.items()}), " " * 6)
        lines.append(f"      used by: {', '.join(uses)}")
        have = set().union(*(systems for _, systems in uses.values()))
        might = [n for n in names if set(uses) & commands_of(SYSTEMS[n])]
        lines += wrapped(only_for(have, might), " " * 6) if only_for(have, might) else []
    return "\n".join(lines)


def default_text(uses):
    """The default value of an option, per command if they differ."""
    defaults = {}
    for name, x in uses.items():
        if x.default not in (None, False, "") and x.option_strings:
            defaults.setdefault(str(x.default), []).append(name)
    if len(defaults) == 1:
        return f" (default: {next(iter(defaults))})"
    if defaults:
        return " (default: " + ", ".join(f"{d} for {'/'.join(n)}" for d, n in defaults.items()) + ")"
    return ""


def parser(system: System, conf, script=None):
    script = script or script_for(system)
    shown = system.name if system.name in script else "<system>"
    p = argparse.ArgumentParser(
        prog=script, formatter_class=argparse.RawDescriptionHelpFormatter,
        description=f"Manage the {system.title} games in RomM.\n\n"
                    "Commands that move or copy games are a preview until you add --apply.\n"
                    "Nothing is ever deleted, only moved. " +
                    ("Only zip and revert can change the collection.\n"
                     "copy turns each game into the form that RomM, RetroArch or DOSBox needs. See docs/DOS.md." if system.packed else
                     "The collection is only read." if system.codes else
                     "Only the commands that look after the\n"
                     "collection can change it, all other commands just read it."),
        epilog=f"examples:\n"
               f"  python3 {script} copy                     preview copying the top 100\n"
               f"  python3 {script} copy --apply             copy the top 100\n"
               f"  python3 {script} copy --top 400 --apply   copy the most popular 400\n"
               f"  python3 {script} copy --title \"Name\"      preview copying one game\n"
               f"  python3 {script} search part of a name    where a game is, and in which versions\n"
               f"  python3 {script} sync --top 100           copy the top 100, and move out the rest\n"
               f"  python3 {script} remove --title \"Name\"    preview taking one game out of RomM\n"
               f"  python3 {script} prune --top 400          preview moving out all other games\n"
               f"  python3 {script} undo --apply             put the games that were moved out back\n"
               f"  python3 {script} list --top 100           show the top 100 and what you have\n"
               f"  python3 {script} list --in-src            top 100 games you could still copy\n"
               f"  python3 {script} missing --top 200        top 200 games the collection lacks\n"
               f"  python3 {script} missing -o json          write them to {shown}_missing.json\n"
               f"  python3 {script} favorites add \"Name\"    always copy this game, and never prune it\n"
               + (f"  python3 {script} copy --target dosbox --dst ~/dosgames   unzipped games for DOSBox\n"
                  f"  python3 {script} zip                      preview storing the collection as one zip per game\n"
                  f"  python3 {script} pack ~/in ~/out          preview packing a whole folder\n" if system.packed else
               f"  python3 {script} duplicates               find games you have twice\n"
               f"  python3 {script} organize                 sort the collection into region folders\n"
               f"  python3 {script} organize --src /mixed --layout \"Games/{{region}}\"   split one mixed folder\n"
               f"  python3 {script} zip                      preview zipping all unzipped games\n"
               f"  python3 {script} convert                  preview making disc images smaller\n") +
               f"  python3 {script} verify                   compare the games with good dumps\n"
               f"  python3 {script} logs                     what was moved before, and what can go back\n\n" +
               f"Each command has its own help: python3 {script} copy --help")
    sub = p.add_subparsers(dest="command", metavar="command", required=True)

    def command(name, text, *, src=False, dst=True, top=None, apply=None, out=True):
        c = sub.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".",
                           formatter_class=Help)
        if apply:
            c.add_argument("--apply", action="store_true", help=apply)
        if top:
            c.add_argument("--top", type=how_many, default=top, metavar="N",
                           help="how many games of the list to use, or all. Your favorites always come on top of that")
        if src:
            c.add_argument("--src", metavar="DIR", default=conf.get("src") or None,
                           help="games folder: a full path, or a path inside the collection folder set in config.ini "
                                "(found by itself if not given)")
        if dst:
            c.add_argument("--dst", metavar="DIR", default=conf.get("dst") or None,
                           help="where the games go: a full path, or a path inside rom_destination, set in config.ini "
                                "(found by itself if not given)")
        if out:
            c.add_argument("-o", "--output", metavar="OUT",
                           help=f"write the result to a file: txt, json or csv makes {shown}_{name}.txt "
                                "and so on in the current folder, or give a file name with one of those endings")
        return c

    def copy_options(c, targets):
        c.set_defaults(prefer=conf["prefer"], incomplete=False)
        if not system.packed and not system.codes:
            c.add_argument("--prefer", metavar="REGIONS", default=conf["prefer"], help="region order, best first")
        if system.discs:
            c.add_argument("--incomplete", action="store_true", help="also copy games with missing discs")
        c.add_argument("--target", choices=targets, default=conf["target"],
                       help="where the games have to run. romm: in the browser, so a copy for all systems leaves out "
                            "the ones that RomM cannot play. all: also the systems that RomM can only store" +
                            (". " + " and ".join(targets[2:]) + ": needs --dst with a full path" if targets[2:] else "") +
                            (". DOS games get the form that the target needs" if system.packed else ""))
        if system.packed:
            c.add_argument("--no-autostart", action="store_true",
                           help="always show the menu, even if the game has a dosbox.bat")
            c.add_argument("--removed", metavar="DIR", default=conf["removed"],
                           help="where games in RomM go when a packed version replaces them")
        c.add_argument("--max-gb", type=float, metavar="GB", help="choose at most this much")
        c.add_argument("--keep-free", type=float, metavar="PERCENT", default=conf["keep_free"],
                       help="part of the disk to leave free")
        c.add_argument("--owner", metavar="UID:GID", default=conf["owner"],
                       help="owner of the copies when run as root")

    def choice_of_games(c):
        c.add_argument("--title", action="append", metavar="NAME", help="only this game, repeat it for more games")
        c.add_argument("--top", type=how_many, metavar="N", help="only the first N games of the list, and your favorites")

    c = command("copy", "copy games from the collection to RomM", src=True, top=100,
                apply="really copy (without this it is a preview)")
    c.add_argument("--title", action="append", metavar="NAME",
                   help="copy this game instead of the list, repeat it for more games")
    c.add_argument("--extra", metavar="FILE", help="text file with more titles to copy, one per line")
    copy_options(c, tuple(t for t in TARGETS if (t != "dosbox" or system.packed) and (t != "retroarch" or system.retroarch)))

    c = command("sync", "make RomM match the list: copy the top and your favorites, and move out the rest", src=True,
                top=100, apply="really copy and move (without this it is a preview)")
    copy_options(c, ("romm", "all"))
    if not system.packed:
        c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games are moved to")

    c = command("prune", "move games that are not on the list out of RomM", src=True, top=PRUNE_TOP,
                apply="really move (without this it is a preview)")
    c.add_argument("--keep", metavar="FILE",
                   help="text file with more titles to keep, one per line. Favorites are always kept")
    c.add_argument("--not-in-src", action="store_true",
                   help="also move games that the collection does not have")
    c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games are moved to")

    c = command("remove", "take games out of RomM by name",
                apply="really move (without this it is a preview)")
    c.add_argument("--title", action="append", metavar="NAME", required=True,
                   help="the game to take out, repeat it for more games")
    c.add_argument("--keep-out", action="store_true", help="also remember it, so that copy and sync never bring it back")
    c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games are moved to")

    c = command("undo", "put the games that were moved out back into RomM", out=False,
                apply="really move (without this it is a preview)")
    c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games were moved to")

    c = command("list", "show the ranked list and where each game is", src=True, top=100)
    c.add_argument("--missing", action="store_true",
                   help="show only games that are in neither place, or incomplete in the collection")
    c.add_argument("--in-src", action="store_true", help="show only games that are in the collection, but not in RomM")
    c.add_argument("--in-dst", action="store_true", help="show only games that are in RomM")

    c = command("missing", "show the games on the list that the collection does not have",
                src=True, dst=False, top=100)
    c.set_defaults(region=None)
    if not system.packed and not system.codes:
        c.add_argument("--region", metavar="REGIONS",
                       help="look per region, for example usa,europe: shows for each one which games you do not "
                            "have from that region (some were never released there)")

    if system.packed:
        c = sub.add_parser("pack", help="pack all games in a folder, without looking at the list", formatter_class=Help,
                           description="Put each game in a zip inside a zip, the only form that starts in the browser. "
                                       "The originals are only read, and files that already exist in the output folder "
                                       "are never overwritten.")
        c.add_argument("source", help="folder with the games")
        c.add_argument("target", help="folder for the packed games, outside the source folder")
        c.add_argument("--apply", action="store_true", help="really pack (without this it is a preview)")
        c.add_argument("--limit", type=int, metavar="N", help="stop after N games, to test first")
        c.add_argument("--no-autostart", action="store_true",
                       help="always show the menu, even if the game has a dosbox.bat")

    c = command("duplicates", "find games that are in the collection more than once", src=True, dst=False,
                apply="move the extra copies to the folder for duplicates (without this it only shows them)")
    c.add_argument("--match", choices=("exact", "loose", "content"), default="exact",
                   help="exact: same game, region and version, in another format or folder. "
                        "loose: also other revisions, languages and editions from the same region. "
                        "content: identical files under any name (slow, reads the files)")
    c.add_argument("--to-delete", metavar="DIR", default=conf["to_delete"], help="where the extra copies are moved to")

    c = command("organize", "sort the collection into region folders, such as Games/USA and Games/Europe",
                src=True, dst=False, apply="really move (without this it is a preview)")
    c.add_argument("--layout", metavar="LAYOUT",
                   help="make this structure, such as Games/{region}, in the system folder or in the folder "
                        "you give with --src (without it: the layout in config.ini, or region folders in --src)")

    c = command("zip", "put each unzipped game in a zip (cartridge systems and DOS)", src=True, dst=False,
                apply="really zip them (without this it is a preview)")
    c.add_argument("--to-delete", metavar="DIR", default=conf["to_delete"], help="where the originals are moved to")

    if system.convert:
        form = system.convert if shown == system.name else "chd or rvz"
        c = command("convert", f"make disc images smaller, as {form} files that play directly", src=True, dst=False,
                    apply="really convert them (without this it is a preview)")
        choice_of_games(c)
        c.add_argument("--to-delete", metavar="DIR", default=conf["to_delete"], help="where the originals are moved to")

    c = command("verify", "compare games with the checksums of good dumps, and find damaged files" if system.dats else
                "find damaged files", src=True, dst=False,
                apply="with --rename: really rename (without this it is a preview)" if system.dats else None)
    choice_of_games(c)
    c.add_argument("--quick", action="store_true", help="believe the checksums that are in a zip or 7z, instead of "
                   "reading everything. Fast, but it does not notice damage")
    c.add_argument("--again", action="store_true", help="also check files that were checked before and did not change")
    if system.dats:
        c.add_argument("--rename", action="store_true", help="give files with a wrong name the official one")
        c.add_argument("--download", action="store_true", help="get the newest list of checksums first, from the "
                       "libretro database on GitHub")

    c = command("search", "search for a game in the collection, in RomM and on the list", src=True)
    c.add_argument("text", nargs="+", help="part of the title, such as: final fantasy 7")

    command("check", "find problems in the collection: missing discs or tracks, empty files, wrong region folder",
            src=True, dst=False)

    c = sub.add_parser("logs", help="show what was moved before, and what can go back", formatter_class=Help,
                       description="Show what earlier commands moved, and whether revert can put it back.")
    c.add_argument("log", nargs="?", help="show the files of this one")
    c = command("revert", "put back what an earlier command moved, see logs", dst=False, out=False,
                apply="really move (without this it is a preview)")
    c.add_argument("log", help="the name that logs shows")
    for name in set(sub.choices) - commands_of(system):  # not for this system
        del sub.choices[name]
        sub._choices_actions = [x for x in sub._choices_actions if x.dest != name]
    p.epilog = "\n".join(x for x in p.epilog.split("\n") if not (
        (m := re.match(rf"  python3 {re.escape(script)} (\w+)", x)) and m.group(1) not in commands_of(system)))
    options = all_options(sub.choices)
    if system.packed:  # the name of --target in older versions
        sub.choices["copy"].add_argument("--for", dest="target", choices=tuple(dos.ENGINES), default=argparse.SUPPRESS,
                                         help=argparse.SUPPRESS)
    c = sub.add_parser("favorites", help="games to always copy and never prune, whatever their place on the list",
                       description="Games that copy always takes and prune always keeps, whatever their place on the "
                                   f"list.\nadd and remove change favorites/{shown}.txt right away.",
                       formatter_class=argparse.RawDescriptionHelpFormatter,
                       epilog=f"examples:\n  python3 {script} favorites add \"Name of the game\" \"Another one\"\n"
                              f"  python3 {script} favorites remove \"Name of the game\"\n"
                              f"  python3 {script} favorites list")
    actions = c.add_subparsers(dest="action", metavar="action", required=True)
    actions.add_parser("list", help="show the favorites", description="Show the favorites.")
    for action, text in (("add", "add one or more games"), ("remove", "take one or more games off the favorites")):
        x = actions.add_parser(action, help=text, description=text[0].upper() + text[1:] + ".")
        x.add_argument("title", nargs="+", help="the whole title, in quotes")
        if action == "add":
            x.add_argument("--anyway", action="store_true", help="also add a title that is not on the list")
    c = sub.add_parser("config", help="show or change the settings in config.ini")
    config_parser(c, script, system)
    p.epilog = (f"all options, and the commands that take them:\n{options}\n\n"
                f"options of config set, which saves them for the next time:\n{config_help(system)}\n\n"
                "paths:\n"
                "  A relative --src starts at the collection folder in config.ini, a relative --dst\n"
                "  in rom_destination. An absolute path is used as it is. --src includes all\n"
                "  folders below it, so all regions are searched.\n\n"
                "settings:\n"
                f"  Folders and other settings are in config.ini, for all systems or in a [{system.name}]\n"
                "  section for this one. Options on the command line win.\n"
                "  layout says where the games are in a system folder, such as Games/{region}.\n"
                "  The folder names of each system are in folders.ini. Change them in config.ini.\n\n" + p.epilog)
    return p


def inside(base, given):
    """A full path is used as it is, any other path starts at the base folder from config.ini."""
    return Path(base).expanduser() / Path(given).expanduser()


def layout(conf):
    """Where the games are inside a system folder, and whether each region has its own folder."""
    parts = [p for p in conf["layout"].strip().split("/") if p not in ("", ".")]
    by_region = bool(parts) and parts[-1].lower() == "{region}"
    folder = parts[:-1] if by_region else parts
    if ".." in folder or any("{" in p or "}" in p for p in folder):
        fail(f"cannot read layout = {conf['layout']} in config.ini. Use for example Games/{{region}}, Games, "
             "{region}, or . for games directly in the system folder.")
    return "/".join(folder), by_region


def folder_names(system, conf, section):
    given = [n.strip() for n in conf.parser[section].get(system.name, "").split(",")]
    names = [n for n in (re.sub(r"^(\./)+|/+$", "", n) for n in given) if n]  # ./DOS/ is just DOS
    if not names:
        fail(f"{system.name} in [{section}] needs one or more folder names, separated by commas.")
    for n in names:
        if "/" in n:
            fail(f"{system.name} in [{section}] has a path: {n}. Only names work there, such as {n.split('/')[-1]}. "
                 f"For a path, use: python3 {script_for(system)} config set --{'src' if section == IN_COLLECTION else 'dst'} {n}")
    return names


def find_folder(base, names, maker):
    """The folder with the first of these names. Case, spaces, punctuation and the maker do not matter."""
    def plain(text):
        return re.sub(r"[^a-z0-9]", "", text.lower())

    folders = [d for d in sorted(base.iterdir()) if d.is_dir()]
    for name in names:
        same = [d for d in folders if plain(d.name) in (plain(name), plain(maker + name))]
        same = [d for d in same if d.name == name] or same
        if len(same) > 1:
            fail(f"these folders in {base} have the same name: {', '.join(d.name for d in same)}. "
                 "Choose one with --src or --dst.")
        if same:
            return same[0]
    return None


def find_src(system: System, given, conf):
    if given:
        path = inside(conf["collection"], given)
        if not path.is_dir():
            fail(f"collection folder not found: {path}")
        return path.resolve()
    found = system_folder(system, conf)
    games = found / layout(conf)[0]
    return (games if games.is_dir() else found).resolve()


def system_folder(system: System, conf):
    """The folder of the system in the collection. Next to the games it can hold emulators and so on."""
    base = Path(conf["collection"])
    if not base.is_dir():
        fail(f"collection not found: {base}. Is the NAS mounted?")
    maker = base / system.maker
    look = [d for d in (maker, base) if d.is_dir()]
    names = folder_names(system, conf, IN_COLLECTION)
    found = next(filter(None, (find_folder(d, names, system.maker) for d in look)), None)
    if not found:
        fail(f"no folder for {system.title} in {look[0]}. Looked for: {', '.join(names)}.\n"
             f"Add its name to [{IN_COLLECTION}] in config.ini, or give the folder with --src.")
    return found.resolve()


def find_dst(system: System, given, conf):
    if given:
        return inside(conf["rom_destination"], given).resolve()
    base = Path(conf["rom_destination"])
    if not base.is_dir():
        fail(f"RomM library not found: {base}")
    names = folder_names(system, conf, IN_DESTINATION)
    return (find_folder(base, names, system.maker) or base / names[0]).resolve()


def ranked_list(system):
    return core.read_list(ROOT / "lists" / f"{system.name}.txt")


def excluded_file(system):
    return ROOT / "excluded" / f"{system.name}.txt"


def excluded(system):
    """The games that copy and sync never take, because of remove --keep-out."""
    file = excluded_file(system)
    return {core.key(n) for names in core.read_list(file) for n in names} if file.is_file() else set()


def top_of_list(system: System, top, quiet=False):
    """(place, names) of the first games of the list, without the ones that have to stay out."""
    if top < 1:
        fail("--top must be 1 or more")
    out = excluded(system)
    games = [(rank, names) for rank, names in enumerate(ranked_list(system), 1) if not out & {core.key(n) for n in names}]
    if len(games) < top < sys.maxsize and not quiet:
        print(f"The {system.title} list has {len(games)} games, so all of them are used.")
    return games[:top]


def load_list(system: System, top):
    return [names for _, names in top_of_list(system, top)]


def favorites_file(system):
    return ROOT / "favorites" / f"{system.name}.txt"


def favorites(system):
    """The favorites, with their place on the list (None if they are not on it) and their other names."""
    file = favorites_file(system)
    if not file.is_file():
        return []
    place = {core.key(n): (rank, names) for rank, names in enumerate(ranked_list(system), 1) for n in names}
    out, seen = [], set()
    for names in core.read_list(file):
        rank, known = next((place[k] for k in map(core.key, names) if k in place), (None, []))
        names = list(dict.fromkeys(names + known))
        keys = {core.key(n) for n in names}
        if not keys & seen:
            out.append((rank, names))
        seen |= keys
    return out


def selection(system, top):
    """The top of the list, with the favorites that are not in it in front: (place, names, is a favorite)."""
    mine = favorites(system)
    starred = {core.key(n) for _, names in mine for n in names}
    games = [(rank, names, bool(starred & {core.key(n) for n in names})) for rank, names in top_of_list(system, top)]
    taken = {rank for rank, _, _ in games}
    first = [(rank, names, True) for rank, names in mine if rank not in taken]
    return first + games, f"top {len(games)}" + (
        f" and {len(first)} favorite{'s' if len(first) > 1 else ''}" if first else "")


def edit_favorites(system, a, conf):
    mine = favorites(system)
    if a.action == "list":
        for rank, names in mine:
            print(f"{names[0]}  [{f'number {rank} on the list' if rank else 'not on the list'}]")
        if not mine:
            print(f"No favorites yet. Add one: python3 {script_for(system)} favorites add \"Name of the game\"")
        return 0
    head = f"# {system.title}: copy always takes these games and prune always keeps them. One per line."
    problems = edit_titles(system, favorites_file(system), head, a.action, a.title,
                           getattr(a, "anyway", False), ("favorite", "favorites"))
    if a.action == "add" and excluded_file(system).is_file():
        edit_titles(system, excluded_file(system), "", "remove", a.title, True, None)
    return 1 if problems else 0


def edit_titles(system, file, head, action, titles, anyway, what):
    """Add titles to a list of your own, or take them off. Returns how many did not work. what: None is silent."""
    lines = file.read_text(encoding="utf-8").splitlines() if file.is_file() else [head]
    ranked, problems, changed = ranked_list(system), 0, False

    def say(text):
        if what:
            print(text)

    for title in titles:
        k = core.key(title)
        if not k or "\n" in title or title.lstrip().startswith("#"):
            fail("give the title of a game")
        names = next((g for g in ranked if k in map(core.key, g)), None)
        keys = {k, *map(core.key, names or [])}
        there = [x for x in lines if x.strip() and not x.lstrip().startswith("#")
                 and keys & {core.key(n) for n in x.split("|")}]
        if action == "remove":
            lines = [x for x in lines if x not in there]
            say(f"removed: {there[0]}" if there else f"not a {what and what[0]}: {title}")
            problems += not there
            changed = changed or bool(there)
        elif there:
            say(f"already a {what and what[0]}: {there[0]}")
        elif names or anyway:
            lines.append((names or [title.strip()])[0])
            say(f"added: {lines[-1]}")
            changed = True
        else:
            near = [g[0] for g in ranked if any(core.matches(title, n) for n in g)][:8] or \
                difflib.get_close_matches(title, [g[0] for g in ranked], 5, 0.7)
            say(f"not on the list, so not added: {title}" + (f"\n  similar: {'; '.join(near)}" if near else "") +
                "\n  To add it as it is, use --anyway")
            problems += 1
    if changed:
        file.parent.mkdir(exist_ok=True)
        file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        give_back(file.parent, file)
    return problems


def output_path(system, command, given):
    """Check the output file before the work starts."""
    if not given:
        return None
    kind = given.lower().lstrip(".")
    path = Path(f"{system.name}_{command}.{kind}") if kind in ("txt", "json", "csv") else Path(given)
    if path.suffix.lower() not in (".txt", ".json", ".csv"):
        fail(f"cannot tell the format of {given}. Use txt, json, csv or a file name with one of those endings.")
    if not path.resolve().parent.is_dir():
        fail(f"folder not found: {path.resolve().parent}")
    return path


def write_output(path, rows, lines, about):
    """txt for people (and for --extra), json for programs, csv for a spreadsheet."""
    if path is None:
        return
    kind = path.suffix.lower()
    if kind == ".json":
        text = json.dumps({**about, "count": len(rows), "items": rows}, indent=2, ensure_ascii=False) + "\n"
        path.write_text(text, encoding="utf-8")
    elif kind == ".csv":
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, list(rows[0]) if rows else ["empty"])
            w.writeheader()
            w.writerows({k: "; ".join(v) if isinstance(v, list) else v for k, v in r.items()} for r in rows)
    else:
        path.write_text("".join(f"{x}\n" for x in lines), encoding="utf-8")
    print(f"Written: {path.resolve()}")


def apart(*folders):
    for i, a in enumerate(folders):
        for b in folders[i + 1:]:
            if a == b or a in b.parents or b in a.parents:
                fail(f"these folders must not contain each other: {a} and {b}")


def checks_folder(system):
    return ROOT / "checksums" / system.name


def read_source(system, src):
    print(f"Collection: {src}")
    games = core.index(src, system)
    bad = ver.broken_files(checks_folder(system) / "results.json")
    if bad:
        left = {}
        for k, found in games.items():
            kept = {v: ok for v, items in found.items() if (ok := [i for i in items if str(i.path) not in bad])}
            if kept:
                left[k] = kept
        out = sum(len(i) for v in games.values() for i in v.values()) - \
            sum(len(i) for v in left.values() for i in v.values())
        if out:
            print(f"{out} damaged files are left out, see: python3 {script_for(system)} verify")
        games = left
    if not games:
        fail("no games found in the collection. Is the NAS mounted?")
    return games


def similar(names, titles, known):
    """Names in the collection that look like a misspelled version of this game."""
    out = []
    for k in {core.key(n) for n in names}:
        close = [t for t in titles if t not in known and abs(len(t) - len(k)) <= 0.2 * len(k)]
        for t in difflib.get_close_matches(k, close, 2, 0.85):
            a, b = re.findall(r"\d+", k), re.findall(r"\d+", t)
            sequel = a != b and (a and b or k[-1].isdigit() or t[-1].isdigit())  # Tekken 2 is not a misspelled Tekken
            if not sequel and titles[t] not in out:
                out.append(titles[t])
    return out[:2]


def list_keys(system, top=None):
    return {core.key(n) for names in ranked_list(system)[:top] for n in names}


def titles_of(games):
    """The key of each game in an index, with a name to show."""
    return {k: next(iter(v.values()))[0].name for k, v in games.items()}


def wanted_titles(system, titles):
    """Games asked for by name. The list knows other names of a game, so they count too."""
    known = ranked_list(system)
    out = []
    for t in titles:
        if not core.key(t):
            fail("--title needs a name")
        out.append(next((names for names in known if core.key(t) in {core.key(n) for n in names}), [t]))
    return out


def copy(system, a, conf):
    target = target_of(conf, a.target if a.target != conf["target"] else None)
    a.engine = engine = "romm" if target == "all" else target
    if engine == "dosbox" and not system.packed:
        fail(f"DOSBox cannot run {system.title} games")
    if engine == "retroarch" and not system.retroarch:
        fail(f"RetroArch cannot run {system.title} games")
    there = "RomM" if engine == "romm" else "the destination"
    if engine != "romm" and (not a.dst or a.dst == conf.get("dst") or not Path(a.dst).expanduser().is_absolute()):
        fail(f"--target {engine} needs --dst with a full path, so that these games do not end up in RomM")
    src, dst = find_src(system, a.src, conf), find_dst(system, a.dst, conf)
    if engine != "romm" and Path(conf["rom_destination"]).resolve() in dst.parents:
        fail(f"{dst} is in the RomM library, and RomM cannot start games made for {engine}")
    apart(src, dst)
    a.games = games = read_source(system, src)
    print(f"RomM:       {dst}" if engine == "romm" else f"For {engine}: {dst}")
    if target == "romm" and not system.browser:
        print(f"Note: RomM cannot play {system.title} games in the browser, only store them for other devices.")
    have = core.index(dst, system)
    print(f"{len(games)} games in the collection, {len(have)} in {there}.\n")
    if a.title:
        wanted = [(n, names, False) for n, names in enumerate(wanted_titles(system, a.title), 1)]
    else:
        wanted = selection(system, a.top)[0]
    wanted += [(None, names, False) for names in (core.read_list(Path(a.extra)) if a.extra else [])]
    prefer = [p.strip().lower() for p in a.prefer.split(",") if p.strip()]

    if not dst.parent.is_dir():
        fail(f"folder not found: {dst.parent}")
    disk = shutil.disk_usage(dst if dst.exists() else dst.parent)
    device = dst.parent.stat().st_dev
    room = disk.free - disk.total * a.keep_free / 100 - PLANNED[device]  # what other systems take in this preview
    if a.max_gb is not None:
        room = min(room, a.max_gb * 1e9)

    rows, todo, total, used, titles, known = [], [], 0, set(), titles_of(games), list_keys(system)
    repack = []
    for rank, names, favorite in wanted:
        keys = list(dict.fromkeys(core.key(n) for n in names))
        row = {"rank": rank, "game": names[0], "status": "", "region": "", "size": "", "note": "",
               "favorite": favorite}
        if any(k in have for k in keys):
            row["status"] = "in dst"
            if system.packed and engine == "romm":
                here = [i for k in keys if k in have for items in have[k].values() for i in items]
                states = [dos.inspect(i.path)[0] for i in here]
                if "packed" not in states and set(states) != {"bad"}:
                    old = here[next(i for i, s in enumerate(states) if s != "bad")]
                    row.update(status="to repack", note="in RomM, but not packed")
                    repack.append((row, old))
        elif any(k in used for k in keys):
            continue
        else:
            found = [(k, core.choose(games[k], prefer, system.formats)) for k in keys if k in games]
            found = [(k, c) for k, c in found if c]
            if not found and any(k in games for k in keys):
                row.update(status="incomplete", note="tracks are missing")
            elif not found:
                row["status"] = "not found"
                near = [] if system.codes else similar(names, titles, known)
                if a.title and not near:
                    near = [n for n in titles.values() if core.matches(names[0], n)][:5]
                row["note"] = "similar: " + "; ".join(near) if near else ""
            else:
                k, best = min(found, key=lambda f: (f[1].incomplete, core.region_rank(f[1].regions, prefer)))
                used.update(keys)
                row.update(region="" if system.packed or system.codes else " ".join(best.regions), size=gb(best.size),
                           note="a disc seems to be missing" if best.incomplete
                           else "" if best.english else "not an English version")
                state, start, why = dos.inspect(best.files[0]) if system.packed else ("", False, "")
                if system.packed and state != "bad":
                    alone = start and not a.no_autostart and engine != "dosbox"
                    row["note"] = ", ".join(filter(None, [dos.todo_note(state, engine), "starts by itself" if alone else ""]))
                    if engine == "dosbox":
                        best.size = dos.unpacked_size(best.files[0])
                        row["size"] = gb(best.size)
                if state == "bad":
                    row.update(status="unusable", note=why)
                elif best.incomplete and not a.incomplete:
                    row["status"] = "incomplete"
                elif total + best.size > room:
                    row["status"] = "no room"
                else:
                    row["status"] = "to copy"
                    total += best.size
                    todo.append((row, best))
        rows.append(row)

    top = min(a.top, len(ranked_list(system)))
    absent = [] if a.title else [r for r in rows if r["favorite"] and r["status"] == "not found"
                                 and not 0 < (r["rank"] or 0) <= top]
    for r in rows:
        if (r["status"] != "in dst" or a.title) and r not in absent:
            extra = ", ".join(x for x in ("favorite" if r["favorite"] else "", r["region"], r["size"], r["note"]) if x)
            print(f"{r['rank'] or '':>5}  {r['status']:<10}  {r['game']}" + (f"  [{extra}]" if extra else ""))
    print("\n" + ", ".join(f"{n} {s}" for s, n in Counter(r["status"] for r in rows).items()))
    print(f"To copy: {len(todo)} games, {gb(total)}. "
          f"Disk: {gb(disk.free)} free of {gb(disk.total)}, keeping {a.keep_free:g}% free.")

    count = Counter(r["status"] for r in rows)
    if count["in dst"] and not a.title:
        print(f"The {count['in dst']} games that are in {there} already are not shown above. To see them: "
              f"python3 {script_for(system)} list --in-dst" + ("" if a.top == 100 else f" --top {'all' if a.top == sys.maxsize else a.top}") +
              ("" if engine == "romm" else f" --dst {dst}"))
    if absent:
        print(f"{len(absent)} favorite{'s are' if len(absent) > 1 else ' is'} not in the collection, and not shown above. "
              f"To see them: python3 {script_for(system)} missing" + ("" if a.top == 100 else
              f" --top {'all' if a.top == sys.maxsize else a.top}"))
    if rows and count["not found"] == len(rows):
        print(f"None of these games were found. The collection folder has for example: "
              f"{'; '.join(sorted(titles.values())[:5])}.\nIf that is not what you expect, choose the folder with --src.")
    if any(r["status"] == "incomplete" for r in rows):
        print("Incomplete games are not copied. Add --incomplete to copy the ones with a missing disc anyway.")
    stays = {core.key(n) for _, names in top_of_list(system, PRUNE_TOP, True) + favorites(system) for n in names}
    loose = [r["game"] for r, _ in todo if a.title and core.key(r["game"]) not in stays]
    if loose and engine == "romm":
        print(f"Not in the top {PRUNE_TOP}, so prune would move it out again: {'; '.join(loose)}.\n"
              f"To prevent that: python3 {script_for(system)} favorites add " + " ".join(f'"{t}"' for t in loose))

    if repack:
        print(f"To repack: {len(repack)} games that are in RomM already, but in a form that may not start.\n"
              f"The old ones move to {before_packing(a, dst)}")

    failed = 0
    if a.apply:
        failed = copy_files(todo, dst, a.owner, system, a)
        if repack:
            failed += repack_files(repack, dst, a)
    else:
        PLANNED[device] += total
        print("\nPreview only, nothing was copied. Add --apply to copy.")
    done = [(r, g) for r, g in todo if r["status"] == ("copied" if a.apply else "to copy")]
    add_up("copied" if a.apply else "to copy", len(done), sum(g.size for _, g in done))
    a.rows = rows
    write_output(a.output, rows, [f"{r['status']}: {r['game']}" for r in rows], {"system": system.name, "top": min(a.top, len(ranked_list(system)))})
    return 1 if failed else 0


def owner_ids(owner):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return tuple(map(int, owner.split(":")))
    return None, None


def before_packing(a, dst):
    return Path(a.removed).resolve() / f"{dst.name}-before-packing"  # not where undo looks


def repack_files(repack, dst, a):
    """Replace games in RomM that are not packed. The old ones are moved away, not deleted."""
    uid, gid = owner_ids(a.owner)
    failed, away = 0, before_packing(a, dst)
    apart(dst, away)
    print()
    for n, (row, item) in enumerate(repack, 1):
        print(f"[{n}/{len(repack)}] repacking {item.name}", flush=True)
        part, final = dst / f".{item.save_as}.part", dst / item.save_as
        try:
            if final.exists() and final != item.path:
                raise OSError(f"{final.name} already exists in RomM")
            dos.build(item.path, part, item.name, "romm", not a.no_autostart)
            if uid is not None:
                os.chown(part, uid, gid)
            os.chmod(part, 0o644)
            if not move([item.path], away):
                raise OSError(f"an older version is in {away} already")
            part.rename(final)
            row["status"] = "repacked"
        except OSError as e:
            failed += 1
            row["status"], row["note"] = "failed", str(e)
            print(f"      failed: {e}")
        finally:
            if part.exists():
                part.unlink()
    print(f"\n{len(repack) - failed} repacked, {failed} failed.")
    return failed


def copy_files(todo, dst, owner, system, a):
    uid, gid = owner_ids(owner)
    if not dst.exists():
        dst.mkdir()
        if uid is not None:
            os.chown(dst, uid, gid)
    failed = 0
    print()
    for n, (row, game) in enumerate(todo, 1):
        print(f"[{n}/{len(todo)}] {game.name} ({gb(game.size)})", flush=True)
        single = len(game.files) == 1
        final = dst / ((game.save_as or game.files[0].name) if single else game.name)
        if system.packed:
            final = dst / (game.name + (".pc" if a.engine == "dosbox" else ".zip"))
        part = dst / f".{final.name}.part"
        try:
            if final.exists():
                raise OSError("this name already exists in the destination")
            made = []
            if not single:
                part.mkdir(exist_ok=True)
                made.append(part)
            if system.packed:
                if part.is_dir():
                    shutil.rmtree(part)  # left over from a copy that was stopped
                dos.build(game.files[0], part, game.name, a.engine, not a.no_autostart)
                made += [part, *part.rglob("*")] if part.is_dir() else [part]
            for f in [] if system.packed else game.files:
                target = part if single else part / f.name
                shutil.copyfile(f, target)
                if target.stat().st_size != f.stat().st_size:
                    raise OSError(f"{f.name} has another size after copying")
                made.append(target)
            for t in made:
                if uid is not None:
                    os.chown(t, uid, gid)
                os.chmod(t, 0o755 if t.is_dir() else 0o644)
            part.rename(final)
            row["status"] = "copied"
        except OSError as e:
            failed += 1
            row["status"], row["note"] = "failed", str(e)
            print(f"      failed: {e}")
        finally:  # also after Ctrl+C: leave nothing half finished in the destination
            if part.is_dir():
                shutil.rmtree(part)
            elif part.exists():
                part.unlink()
    print(f"\n{len(todo) - failed} copied, {failed} failed.")
    return failed


def entries(system, folder):
    """The games in a RomM folder: each file or folder at the top level is one entry."""
    for p in sorted(folder.iterdir()):
        if p.name.startswith((".", "@", "#")):
            continue
        if system.packed:
            game = p.is_dir() or p.suffix.lower() == ".zip"
            yield p, core.key(core.dos_title(p)) if game else None
        elif p.is_dir():
            yield p, core.key(core.split_disc(p.name)[1] if system.discs else p.name)
        else:
            stem = core.label(p, folder, system)[0]
            ok = p.suffix.lower() in system.formats
            yield p, core.key(core.split_disc(stem)[1] if system.discs else stem) if ok else None


def size_of(p):
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size


def prune(system, a, conf):
    dst = find_dst(system, a.dst, conf)
    if not dst.is_dir():
        fail(f"RomM folder not found: {dst}")
    away = Path(a.removed).resolve() / dst.name
    apart(dst, away)
    wanted = load_list(system, a.top)
    if a.keep:
        wanted += core.read_list(Path(a.keep))
    wanted += [names for _, names in favorites(system)]
    keep = {core.key(n) for names in wanted for n in names}
    in_src = set()
    if not a.not_in_src:
        src = find_src(system, a.src, conf)
        apart(src, dst)
        apart(src, away)
        in_src = set(a.games if getattr(a, "games", None) else read_source(system, src))
    print(f"RomM:       {dst}\n")

    rows, go, total = [], [], 0
    for p, k in entries(system, dst):
        if k is None:
            status = "not a game"
        elif k in keep:
            status = "keep"
        elif not a.not_in_src and k not in in_src:
            status = "stays, not in src"
        else:
            status = "to move"
            total += size_of(p)
            go.append(p)
        rows.append({"file": p.name, "status": status})
    for r in rows:
        if r["status"] != "keep":
            print(f"{r['status']:<18} {r['file']}")
    print("\n" + (", ".join(f"{n} {s}" for s, n in Counter(r["status"] for r in rows).items()) or "RomM has no games here."))
    print(f"To move out: {len(go)}, {gb(total)}.")
    if a.apply and go:
        moved = move(go, away, log_file(system, "prune"))
        print(f"{moved} moved to {away}\nThe space is only free after you delete that folder yourself.")
    elif go:
        print(f"\nPreview only, nothing was moved. Add --apply to move them to {away}")
        print(f"To keep a game: python3 {script_for(system)} favorites add \"Name of the game\"")
    add_up("moved out" if a.apply else "to move out", len(go), total)
    a.moved = rows
    write_output(a.output, rows, [f"{r['status']}: {r['file']}" for r in rows], {"system": system.name, "top": min(a.top, len(ranked_list(system)))})
    return 0


def move(paths, folder, log=None):
    """Move files into a folder, and write it down so that revert can put them back."""
    folder.mkdir(parents=True, exist_ok=True)
    if paths and folder.stat().st_dev != paths[0].parent.stat().st_dev:
        fail(f"{folder} is on another disk. Choose a folder on the same disk with --removed.")
    moved = 0
    for p in paths:
        if (folder / p.name).exists():
            print(f"skipped, already there: {p.name}")
            continue
        p.rename(folder / p.name)
        moved += 1
        if log:
            col.write_log(log, [(p, folder / p.name)])
    if log and moved:
        give_back(log.parent, log)
        print(f"To put them back: python3 {SCRIPT} revert {log.stem} --apply")
    return moved


def remove(system, a, conf):
    """Take games out of RomM by name."""
    dst = find_dst(system, a.dst, conf)
    if not dst.is_dir():
        fail(f"RomM folder not found: {dst}")
    away = Path(a.removed).resolve() / dst.name
    apart(dst, away)
    print(f"RomM:       {dst}\n")
    here = [(p, k) for p, k in entries(system, dst) if k]
    ranks = {core.key(n): rank for rank, names in enumerate(ranked_list(system), 1) for n in names}
    mine = {core.key(n) for _, names in favorites(system) for n in names}
    rows, go, back = [], [], []
    for names in wanted_titles(system, a.title):
        keys = {core.key(n) for n in names}
        found = [p for p, k in here if k in keys]
        go += [p for p in found if p not in go]
        for p in found:
            size = size_of(p)
            rows.append({"game": names[0], "status": "to move", "file": p.name, "size_bytes": size})
            print(f"to move     {p.name}  ({gb(size)})")
        if not found:
            near = [p.name for p, _ in here if core.matches(names[0], p.name)][:5]
            rows.append({"game": names[0], "status": "not found", "file": "", "size_bytes": 0})
            print(f"not found   {names[0]}" + (f"  [similar: {'; '.join(near)}]" if near else ""))
        elif keys & mine:
            back.append(f"{names[0]} is a favorite")
        elif keys & set(ranks):
            back.append(f"{names[0]} is number {min(ranks[k] for k in keys if k in ranks)} on the list")
    if back and not a.keep_out:
        print(f"\n{', '.join(back)}, so copy or sync can bring it back. To prevent that, add --keep-out")
    if a.apply and go:
        print(f"\n{move(go, away, log_file(system, 'remove'))} moved to {away}")
        if a.keep_out:
            titles = list(dict.fromkeys(r["game"] for r in rows if r["file"]))
            edit_titles(system, excluded_file(system), f"# {system.title}: copy and sync never take these games. "
                        "favorites add, or taking out the line, allows them again.", "add", titles, True, None)
            if favorites_file(system).is_file():
                edit_titles(system, favorites_file(system), "", "remove", titles, True, None)
            print(f"They stay out: {'; '.join(titles)}. The list is in {excluded_file(system)}")
    elif go:
        print(f"\nPreview only, nothing was moved. Add --apply to move them to {away}")
    add_up("moved out" if a.apply else "to move out", len(go), sum(r["size_bytes"] for r in rows))
    write_output(a.output, rows, [f"{r['status']}: {r['file'] or r['game']}" for r in rows], {"system": system.name})
    return 0 if go else 1


def sync(system, a, conf):
    """copy and prune with the same list. Nothing leaves RomM if copying failed."""
    a.title = a.extra = a.keep = None
    a.not_in_src, out, a.output = False, a.output, None
    code = copy(system, a, conf)
    if code:
        print("\nCopying failed, so nothing is moved out. Solve that first and run it again.")
        return code
    moved = []
    if find_dst(system, a.dst, conf).is_dir():
        print("\nIn RomM, but not on the list:")
        prune(system, a, conf)
        moved = [{"rank": "", "game": r["file"], "status": r["status"], "region": "", "size": "", "note": "",
                  "favorite": False} for r in a.moved if r["status"] != "keep"]
    rows = a.rows + moved
    write_output(out, rows, [f"{r['status']}: {r['game']}" for r in rows],
                 {"system": system.name, "top": min(a.top, len(ranked_list(system)))})
    return 0


def undo(system, a, conf):
    dst = find_dst(system, a.dst, conf)
    away = Path(a.removed).resolve() / dst.name
    back = sorted(away.iterdir()) if away.is_dir() else []
    if not back:
        print(f"Nothing to put back in {away}")
        return 0
    for p in back:
        print(p.name)
    if a.apply:
        print(f"\n{move(back, dst, log_file(system, 'undo'))} put back in {dst}")
    else:
        print(f"\n{len(back)} would go back to {dst}. Add --apply to do it.")
    return 0


def show(system, a, conf):
    wanted, about = selection(system, a.top)
    dst = find_dst(system, a.dst, conf)
    have = core.index(dst, system)
    games = read_source(system, find_src(system, a.src, conf))
    print(f"RomM:       {dst}")
    show_only = {s for on, group in ((a.missing, ("missing", "incomplete")), (a.in_src, ("in src",)),
                                     (a.in_dst, ("in dst",))) if on for s in group}
    rows, counts, titles, known = [], Counter(), titles_of(games), list_keys(system)
    print()
    for rank, names, favorite in wanted:
        keys = {core.key(n) for n in names}
        where = "missing"
        if keys & set(have):
            where = "in dst"
        elif keys & set(games):
            best = [core.choose(games[k], [], system.formats) for k in keys if k in games]
            where = "in src" if any(b and not b.incomplete for b in best) else "incomplete"
        counts[where] += 1
        if show_only and where not in show_only:
            continue
        near = similar(names, titles, known) if where == "missing" and not system.codes else []
        rows.append({"rank": rank, "game": names[0], "status": where, "similar": near, "favorite": favorite})
        note = ", ".join(filter(None, ["favorite" if favorite else "", f"similar: {'; '.join(near)}" if near else ""]))
        print(f"{rank or '':>5}  {where:<10}  {names[0]}" + (f"  [{note}]" if note else ""))
    print(f"\n{about[0].upper()}{about[1:]}: " + ", ".join(f"{n} {s}" for s, n in counts.items()))
    write_output(a.output, rows, [f"{r['status']}: {r['game']}" for r in rows], {"system": system.name, "top": min(a.top, len(ranked_list(system)))})
    return 0


def scan(system, src):
    print(f"Collection: {src}\n", flush=True)
    units, loose = col.scan(src, system)
    if not units:
        fail("no games found in the collection. Is the NAS mounted?")
    return units, loose


def missing(system, a, conf):
    wanted, about = selection(system, a.top)
    asked = [r.strip().lower() for r in (a.region or "").split(",") if r.strip()]
    for r in asked:
        if r not in core.REGIONS:
            fail(f"unknown region: {r}. Known: {', '.join(core.REGIONS)}")
    src = find_src(system, a.src, conf)
    units, _ = scan(system, src)
    if system.packed:  # a file that cannot be played still has to be found somewhere else
        listed = {core.key(n) for _, names, _ in wanted for n in names}
        for u in units:
            if u.key in listed:
                u.broken = dos.inspect(u.path)[0] == "bad"
    have = {}
    for v in col.versions([u for u in units if not u.junk], src, system):
        where, whole = have.setdefault(v.units[0].key, (set(), set()))
        where.update(v.units[0].regions)
        if v.complete:
            whole.update(v.units[0].regions)
    known = list_keys(system)
    titles = {u.key: u.name for u in units if not u.junk}
    rows, lines = [], []
    for region in asked or [None]:
        part = []
        for rank, names, favorite in wanted:
            found, whole = set(), set()
            for k in {core.key(n) for n in names}:
                f, w = have.get(k, (set(), set()))
                found |= f
                whole |= w
            if region:
                ok, some = region in whole or "world" in whole, region in found
            else:
                ok, some = bool(whole), bool(found)
            if ok:
                continue
            near = [] if found or system.codes else similar(names, titles, known)
            row = {"rank": rank, "game": names[0], "other_names": names[1:], "similar": near,
                   "status": "incomplete" if some else "missing",
                   "have_regions": sorted(core.REGION_FOLDERS.get(r, r) for r in found), "favorite": favorite}
            if region:
                row = {"region": core.REGION_FOLDERS[region], **row}
            part.append(row)
        if region:
            title = f"{core.REGION_FOLDERS[region]}: {len(part)} of the {about} missing"
            print(title)
            lines.append(f"# {title}")
        for r in part:
            note = "the file in the collection is broken or has no DOS program" if system.packed else \
                "incomplete, a disc or track is missing"
            note = note if r["status"] == "incomplete" else ""
            if region and r["have_regions"] and not note:
                note = "you have: " + ", ".join(r["have_regions"])
            if r["similar"]:
                note = "similar: " + "; ".join(r["similar"])
            note = ", ".join(filter(None, ["favorite" if r["favorite"] else "", note]))
            print(f"{r['rank'] or '':>5}  {r['game']}" + (f"  [{note}]" if note else ""))
            lines.append(" | ".join([r["game"]] + r["other_names"]))
        if region:
            print()
        rows += part
    if not asked:
        print(f"\n{len(rows)} of the {about} missing.")
    write_output(a.output, rows, lines, {"system": system.name, "top": min(a.top, len(ranked_list(system)))})
    return 0


def search(system, a, conf):
    text = " ".join(a.text)
    if not core.key(text):
        fail("give at least one letter or number to search for")
    ranked = ranked_list(system)
    listed = {core.key(n): (rank, names) for rank, names in enumerate(ranked, 1) for n in names}
    # Other names of a game count too, so a search for Probotector also finds Contra.
    hits = {k for rank, names in listed.values() if any(core.matches(text, n) for n in names) for k in map(core.key, names)}
    src = find_src(system, a.src, conf)
    places = [("src", src)]
    if a.dst or Path(conf["rom_destination"]).is_dir():
        places.append(("dst", find_dst(system, a.dst, conf)))
    games = {}
    for place, folder in places:
        print(f"{'Collection:' if place == 'src' else 'RomM:      '} {folder}")
        if not folder.is_dir():
            continue
        for v in col.versions(col.scan(folder, system)[0], folder, system):
            u = v.units[0]
            if u.key in hits or core.matches(text, u.name):
                game = listed[u.key][1][0] if u.key in listed else re.sub(r"\s*[\(\[].*", "", u.name) or u.name
                note = ("update or DLC" if u.addon else "beta, demo or hack" if u.junk
                        else "" if v.complete else "incomplete")
                games.setdefault(core.key(game), (game, []))[1].append((place, folder, v, note))
    if len(places) == 1:
        print("RomM:       not found here, so only the collection is searched")
    for k in hits:
        names = listed[k][1]
        games.setdefault(core.key(names[0]), (names[0], []))
    print()
    rows, lines = [], []
    order = {k: listed[k][0] if k in listed else len(ranked) + 1 for k in games}
    for k in sorted(games, key=lambda k: (order[k], games[k][0])):
        game, found = games[k]
        rank = listed[k][0] if k in listed else None
        lines.append(f"{game}  [{f'number {rank} on the list' if rank else 'not on the list'}]")
        if not found:
            lines.append("  missing")
            rows.append({"game": game, "rank": rank, "where": "missing", "file": "", "regions": [], "size_bytes": 0, "note": ""})
        for place, folder, v, note in sorted(found, key=lambda f: (f[0] == "dst", str(f[2].units[0].path))):
            u = v.units[0]
            file = str(u.path.relative_to(folder))
            discs = f"{len(v.discs)} discs" if len(v.discs) > 1 else ""
            about = ", ".join(x for x in (gb(v.size), discs, note) if x)
            lines.append(f"  in {place}  {file}  ({about})")
            rows.append({"game": game, "rank": rank, "where": f"in {place}", "file": file,
                         "regions": [core.REGION_FOLDERS.get(r, r) for r in u.regions], "size_bytes": v.size, "note": note})
    print("\n".join(lines) if lines else f"Nothing found for: {text}")
    write_output(a.output, rows, lines, {"system": system.name, "search": text})
    return 0 if rows else 1


def writable(src):
    if not os.access(src, os.W_OK):
        fail(f"cannot change files in {src}. Run this where the collection is writable, for example on the NAS.")


def log_file(system, command):
    return ROOT / "logs" / f"{command}_{system.name}_{time.strftime('%Y%m%d_%H%M%S')}.jsonl"


def carry_out(system, command, moves):
    log = log_file(system, command)
    done, problems = col.move_logged(moves, log)
    for p in problems:
        print(f"skipped: {p}")
    print(f"\n{done} files moved, {len(problems)} skipped.")
    give_back(log.parent, log)
    print(f"To put them back: python3 {SCRIPT} revert {log.stem} --apply")
    return 1 if problems else 0


def same_disk(folder, src):
    near = folder
    while not near.exists():
        near = near.parent
    if near.stat().st_dev != src.stat().st_dev:
        fail(f"{folder} is on another disk than the collection. Choose a folder on the same share.")


def parking(system, a, conf, src):
    """Where files from the collection go that are not needed any more."""
    base = Path(conf["collection"]).resolve()
    rel = src.relative_to(base) if base in src.parents else Path(system.name)
    away = Path(a.to_delete).resolve()
    if a.apply:
        writable(src)
        if away == src or src in away.parents:
            fail("the to_delete folder must be outside the games folder")
        same_disk(away, src)
    return away / rel


def duplicates(system, a, conf):
    src = find_src(system, a.src, conf)
    away = parking(system, a, conf, src)
    units, _ = scan(system, src)
    found = col.doubles(units, src, system, a.match)
    rows, lines, moves, size = [], [], [], 0
    for d in found:
        name = d.keep.units[0].name
        head = name if d.sure else f"{name}  [look at this one yourself: {d.why}]"
        print(head)
        lines.append(head)
        for v, what in [(d.keep, "keep")] + [(v, "extra") for v in d.extra]:
            if not d.sure:
                what = "check"
            for u in v.units:
                path = str(u.path.relative_to(src))
                print(f"  {what:<6} {path}  ({gb(u.size)})")
                lines.append(f"  {what:<6} {path}")
                rows.append({"game": name, "action": what, "file": path, "size_bytes": u.size, "note": d.why})
        if d.sure:
            for v in d.extra:
                size += v.size
                moves += [(f, away / f.relative_to(src)) for f in v.files]
    sure = sum(d.sure for d in found)
    print(f"\n{sure} games with extra copies, {gb(size)} in {len(moves)} files. "
          f"{len(found) - sure} to look at yourself.")
    write_output(a.output, rows, lines, {"system": system.name, "match": a.match})
    if a.apply and moves:
        return carry_out(system, "duplicates", moves)
    if moves:
        print(f"Nothing was moved. Add --apply to move the extra copies to {away}")
    return 0


def own_units(system, base, skip=None):
    """The games in a system folder, without the ones that belong to emulators and so on."""
    units, other = col.own_games(col.scan(base, system, skip)[0], base)
    if other:
        print(f"Left alone, because these folders do not look like games: {', '.join(other)}\n")
    return units


def organize(system, a, conf):
    own = bool(a.layout)
    if own:
        conf["layout"] = a.layout
    folder, by_region = layout(conf)
    if not by_region:
        fail(f"layout = {conf['layout']} has no region folders, so there is nothing to organize. "
             "To use them, end it with {region}, in config.ini or with --layout.")
    base = find_src(system, a.src, conf) if a.src else system_folder(system, conf)
    games = base / folder if own or not a.src else base
    if base.name.lower() in core.REGION_FOLDERS:
        fail(f"{base} is a region folder. Give the folder above it, so that games can move between regions.")
    if a.apply:
        writable(base)
    print(f"Collection: {base}\n", flush=True)
    units = col.scan(games, system)[0] if games != base and games.is_dir() else []
    if games == base and a.src and not own:
        loose = col.scan(base, system)[0]
    else:
        loose = own_units(system, base, games if games != base else None)
    if not units and not loose:
        fail("no games found in the collection. Is the NAS mounted?")
    moves = col.region_moves(units, games) + col.region_moves(loose, base, games)
    rows = [{"file": str(o.relative_to(base)), "to": str(n.relative_to(base)),
             "note": "the target already exists" if n.exists() else ""} for o, n in moves]
    lines = []
    for r in rows:
        lines.append(f"{r['file']} -> {r['to']}" + (f"  [{r['note']}]" if r["note"] else ""))
        print(lines[-1])
    counts = Counter(n.relative_to(games).parts[0] for _, n in moves)
    print(f"\n{len(rows)} files to move" + (": " + ", ".join(f"{n} to {f}" for f, n in counts.most_common()) if rows else
                                            ", everything is in the right region folder") + ".")
    write_output(a.output, rows, lines, {"system": system.name})
    if a.apply and moves:
        return carry_out(system, "organize", moves)
    if moves:
        print("Preview only, nothing was moved. Add --apply to move them.")
    return 0


def zip_games(system, a, conf):
    src = find_src(system, a.src, conf)
    away = parking(system, a, conf, src)
    print(f"Collection: {src}\n", flush=True)
    whole = not a.src and src == system_folder(system, conf)
    units = own_units(system, src) if whole else col.scan(src, system)[0]
    if not units:
        fail("no games found in the collection. Is the NAS mounted?")
    rows, todo, names = [], [], set()
    for u in units:
        if u.ext in ARCHIVES:
            continue
        target = u.path.with_suffix(".zip")
        if system.packed:
            target = u.path.with_name(re.sub(r"\.pc$", "", u.path.name, flags=re.I) + ".zip")
            state, _, why = dos.inspect(u.path)
            if state == "bad":
                rows.append({"file": str(u.path.relative_to(src)), "status": f"skipped, {why}", "size_bytes": u.size})
                continue
        taken = target.exists() or target in names
        names.add(target)
        rows.append({"file": str(u.path.relative_to(src)), "status": "zip already exists" if taken else "to zip",
                     "size_bytes": u.size})
        if not taken:
            todo.append((u, rows[-1]))
    lines = [f"{r['status']}: {r['file']}" for r in rows]
    if not a.apply:
        print("\n".join(lines))
    packed = sum(u.ext in ARCHIVES for u in units)
    print(f"{packed} games are zipped already, {len(todo)} to zip ({gb(sum(u.size for u, _ in todo))}), "
          f"{len(rows) - len(todo)} skipped.")
    if not a.apply:
        if todo:
            print(f"Preview only, nothing was changed. Add --apply to zip them.\nThe originals then move to {away}")
        write_output(a.output, rows, lines, {"system": system.name})
        return 0
    log, before, after, failed = log_file(system, "zip"), 0, 0, 0
    log.parent.mkdir(parents=True, exist_ok=True)
    for n, (u, row) in enumerate(todo, 1):
        print(f"[{n}/{len(todo)}] {u.path.relative_to(src)}", flush=True)
        try:
            if system.packed:
                old = u.size
                name = re.sub(r"\.pc$", "", u.path.name, flags=re.I) + ".zip"
                new = col.zip_dos(u.path, u.path.with_name(name), away / u.path.relative_to(src), log)
            else:
                old, new = col.zip_file(u.path, away / u.path.relative_to(src), log)
            before, after, row["status"] = before + old, after + new, "zipped"
        except OSError as e:
            failed, row["status"] = failed + 1, f"failed: {e}"
            print(f"      failed: {e}")
    print(f"\n{len(todo) - failed} zipped, {failed} failed. {gb(before)} became {gb(after)}.")
    if len(todo) > failed:
        print(f"The originals are in {away}. The space is only free after you delete them yourself.\n"
              f"To go back: python3 {SCRIPT} revert {log.stem} --apply")
    write_output(a.output, rows, [f"{r['status']}: {r['file']}" for r in rows], {"system": system.name})
    return 1 if failed else 0


def picked(system, units, a):
    """Only the games that --title and --top ask for."""
    if not a.title and a.top is None:
        return units
    keys = {core.key(n) for names in wanted_titles(system, a.title or []) for n in names}
    if a.top is not None:
        keys |= {core.key(n) for _, names, _ in selection(system, a.top)[0] for n in names}
    units = [u for u in units if u.key in keys]
    if not units:
        fail("the collection has none of these games")
    return units


def verify(system, a, conf):
    folder = checks_folder(system)
    if getattr(a, "download", False):
        ver.download(system, folder)
        give_back(folder.parent, folder, *folder.iterdir())
    known = ver.read_dats(folder) if system.dats and folder.is_dir() else {}
    if system.dats and not known:
        fail(f"there is no list of checksums for {system.title} yet. Get it from the internet, once: "
             f"python3 {script_for(system)} verify --download")
    if not system.dats:
        print(f"There are no official checksums for {system.title}, so this only finds damaged files.")
    by_crc = {crc: names for (crc, _), names in known.items()}
    listed = {n for names in known.values() for n in names}
    src = find_src(system, a.src, conf)
    units = picked(system, scan(system, src)[0], a)
    results = ver.Results(folder / "results.json")
    if a.again:
        for u in units:
            results.rows.pop(str(u.path), None)
    rows, lines, counts, reasons, wrong, last = [], [], Counter(), Counter(), [], time.monotonic()
    try:
        for n, u in enumerate(units, 1):
            official = ""
            try:
                status, note, official = ver.judge(system, u, ver.read(system, u, a.quick, results), known, by_crc,
                                                    listed)
            except ver.Skip as e:
                status, note = ver.SKIPPED, str(e)
                reasons[note] += 1
            counts[status] += 1
            file = str(u.path.relative_to(src))
            rows.append({"file": file, "status": status, "note": note, "official_name": official})
            if status in (ver.BROKEN, ver.NAME, ver.UNKNOWN):
                lines.append(f"{status:<11} {file}" + (f"  [{note}]" if note else ""))
                print(lines[-1], flush=True)
            if status == ver.NAME and len(u.files) == 1 and not u.path.is_dir():
                wrong.append((u.path, u.path.with_name(official + u.path.suffix)))
            if time.monotonic() - last > 20:
                last = time.monotonic()
                print(f"  ... {n} of {len(units)} checked", flush=True)
                results.save()
    finally:  # after Ctrl+C it goes on where it was
        results.save()
        give_back(folder.parent, folder, results.file)
    print()
    for status, about in ver.MEANING.items():
        if counts[status]:
            print(f"{counts[status]:>6} {status:<11} {about}")
    for note, n in reasons.most_common():
        print(f"       {n} not checked: {note}")
    if counts[ver.BROKEN]:
        print("copy and sync leave the broken files out.")
    write_output(a.output, rows, lines, {"system": system.name})
    if getattr(a, "rename", False) and wrong:
        for old, new in wrong:
            print(f"{old.relative_to(src)} -> {new.name}" + ("  [the target already exists]" if new.exists() else ""))
        if a.apply:
            writable(src)
            return carry_out(system, "rename", wrong)
        print("Preview only, nothing was renamed. Add --apply to rename them.")
    elif wrong:
        print(f"To give {len(wrong)} files their official name, add --rename")
    return 0


def convert(system, a, conf):
    src, form = find_src(system, a.src, conf), system.convert
    away = parking(system, a, conf, src)
    print(f"Collection: {src}\n", flush=True)
    whole = not a.src and src == system_folder(system, conf)
    units = own_units(system, src) if whole else col.scan(src, system)[0]
    if not units:
        fail("no games found in the collection. Is the NAS mounted?")
    rows, todo, already = [], [], 0
    for u in picked(system, units, a):
        why = conv.reason_to_skip(u, form)
        already += why == "already"
        if why != "already":
            rows.append({"file": str(u.path.relative_to(src)), "status": f"skipped, {why}" if why else "to convert",
                         "size_bytes": u.size, "new_size_bytes": ""})
        if not why:
            todo.append((u, rows[-1]))
    lines = [f"{r['status']}: {r['file']}" for r in rows]
    if not a.apply:
        print("\n".join(lines))
    print(f"{already} games are {form} already, {len(todo)} to convert ({gb(sum(u.size for u, _ in todo))}), "
          f"{len(rows) - len(todo)} skipped.")
    absent = [t for t in conv.needs([u for u, _ in todo], form) if not tools.available(t)] if todo else []
    for t in absent:
        print(f"You still need {t}. {tools.TOOLS[t][1]}")
    if not a.apply:
        if todo:
            print(f"Preview only, nothing was changed. Add --apply to convert them.\nThe originals then move to {away}")
        write_output(a.output, rows, lines, {"system": system.name})
        return 0
    if absent:
        fail("nothing was converted")
    log, before, after, failed = log_file(system, "convert"), 0, 0, 0
    for n, (u, row) in enumerate(todo, 1):
        print(f"[{n}/{len(todo)}] {u.path.relative_to(src)} ({gb(u.size)})", flush=True)
        try:
            old, new = u.size, conv.convert(u, form, src, away, log)
            before, after, row["status"], row["new_size_bytes"] = before + old, after + new, "converted", new
        except OSError as e:
            failed, row["status"] = failed + 1, f"failed: {e}"
            print(f"      failed: {e}")
    print(f"\n{len(todo) - failed} converted, {failed} failed. {gb(before)} became {gb(after)}.")
    if len(todo) > failed:
        give_back(log.parent, log)
        print(f"The originals are in {away}. The space is only free after you delete them yourself.\n"
              f"To go back: python3 {SCRIPT} revert {log.stem} --apply")
    write_output(a.output, rows, [f"{r['status']}: {r['file']}" for r in rows], {"system": system.name})
    return 1 if failed else 0


def check(system, a, conf):
    src = find_src(system, a.src, conf)
    units, loose = scan(system, src)
    rows = []

    def problem(kind, path):
        rows.append({"problem": kind, "file": str(path.relative_to(src))})

    for v in col.versions(units, src, system):
        broken = [u for u in v.units if u.broken]
        for u in broken:
            problem("missing track", u.path)
        if not broken and not v.complete:
            problem("missing disc", v.units[0].path)
    for u in units:
        if u.size == 0:
            problem("empty file", u.path)
        if u.regions == ("unknown",) and not u.addon:
            problem("no region", u.path)
    for f in loose:
        problem("track without a cue or gdi file", f)
    by_region = layout(conf)[1] and src.name.lower() not in core.REGION_FOLDERS
    for f in dict.fromkeys(old for old, _ in (col.region_moves(units, src) if by_region else [])):
        problem("wrong region folder", f)
    rows.sort(key=lambda r: (r["problem"], r["file"]))
    lines = [f"{r['problem']}: {r['file']}" for r in rows]
    print("\n".join(lines) if lines else "No problems found.")
    if rows:
        print("\n" + ", ".join(f"{n} {k}" for k, n in Counter(r["problem"] for r in rows).most_common()))
    write_output(a.output, rows, lines, {"system": system.name})
    return 0


LOG_NAME = re.compile(r"([a-z]+)_([a-z0-9]+)_(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)\d\d$")


def find_log(name):
    for p in (Path(name), ROOT / name, ROOT / "logs" / name, ROOT / "logs" / f"{name}.jsonl"):
        if p.is_file():
            return p
    fail(f"log not found: {name}. To see them: python3 {SCRIPT} logs")


def show_logs(systems, name=None):
    """What was moved before. Newest last, so that it is right above the prompt."""
    if name:
        for new, old in reversed(col.read_log(find_log(name))):
            print(f"{old}\n  -> {new}" + ("" if new.exists() else "  [not there any more]"))
        return 0
    rows = []
    for p in (ROOT / "logs").glob("*.jsonl"):
        m = LOG_NAME.match(p.stem)
        if m and m[2] in systems:
            moves = col.read_log(p)
            back = sum(new.exists() and not old.exists() for new, old in moves)
            state = "yes" if back == len(moves) else "no" if not back else f"{back} files"
            rows.append((f"{m[3]}-{m[4]}-{m[5]} {m[6]}:{m[7]}", m[1], m[2], len(moves), state, p.stem))
    if not rows:
        print("Nothing was moved yet.")
        return 0
    print(f"{'when':<18}{'command':<12}{'system':<16}{'files':>6}  {'can go back':<13}name")
    for when, command, system, n, state, stem in sorted(rows):
        print(f"{when:<18}{command:<12}{system:<16}{n:>6}  {state:<13}{stem}")
    print(f"\nTo see the files: python3 {SCRIPT} logs NAME\nTo put them back: python3 {SCRIPT} revert NAME")
    return 0


def revert(system, a, conf):
    log = find_log(a.log)
    moves = [(old, new) for old, new in col.read_log(log) if old.exists()]
    for old, new in moves:
        print(new)
    if a.apply and moves:
        return carry_out(system, "revert", moves)
    print(f"\n{len(moves)} files " + ("to move back. Add --apply to do it." if moves else "to move back."))
    return 0


COMMANDS = {"copy": copy, "prune": prune, "undo": undo, "list": show, "search": search, "missing": missing,
            "duplicates": duplicates, "organize": organize, "zip": zip_games, "check": check,
            "sync": sync, "remove": remove, "verify": verify, "convert": convert,
            "logs": lambda system, a, conf: show_logs([system.name], a.log), "revert": revert,
            "favorites": edit_favorites,
            "config": config, "pack": lambda system, a, conf: dos.pack(a)}


def main(name, argv=None, script=None):
    """Run one command for one system. script is how the help calls it, if that is not about this system."""
    system = SYSTEMS[name]
    if argv and argv[0] in COMMANDS and argv[0] not in commands_of(system):
        fail(why_not(system, argv[0]))
    conf = settings(system)
    if script:
        conf["src"] = conf["dst"] = ""
    a = parser(system, conf, script).parse_args(argv)
    try:
        if hasattr(a, "output"):
            a.output = output_path(system, a.command, a.output)
        code = COMMANDS[a.command](system, a, conf)
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run it again to continue; finished games are skipped.")
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    except PermissionError as e:
        fail(f"your user has no access to {e.filename}\n"
             "Run it as a user that has, for example with sudo, or choose another folder with --src or --dst.\n"
             "Without those, the folder comes from the paths in config.ini and the names in folders.ini.")
    except OSError as e:
        fail(e)
    sys.exit(code)
