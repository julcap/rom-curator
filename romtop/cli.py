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
from . import dos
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
    "--to-delete": "where duplicates moves extra copies to, and zip the originals",
    "--apply": "really do it (without this it is a preview)",
    "--removed": "where prune moves games to, and undo takes them from",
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
        defaults = {}
        for name, x in uses:
            if x.default not in (None, False) and x.option_strings:
                defaults.setdefault(str(x.default), []).append(name)
        if len(defaults) == 1:
            text += f" (default: {next(iter(defaults))})"
        elif defaults:
            text += " (default: " + ", ".join(f"{d} for {'/'.join(n)}" for d, n in defaults.items()) + ")"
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


def commands_of(system):
    """The commands that a system has."""
    if system.packed:
        return {"copy", "prune", "undo", "list", "missing", "search", "favorites", "pack", "zip", "revert", "config"}
    if system.codes:  # these sets belong to one emulator version, so their files stay where they are
        return {"copy", "prune", "undo", "list", "missing", "search", "favorites", "config"}
    return set(COMMANDS) - {"pack"}


def overview(leave_out=()):
    """The commands and options for romtop.py, without values that differ per system."""
    system = next(iter(SYSTEMS.values()))
    conf = settings(system)
    conf["src"] = conf["dst"] = ""
    commands = parser(system, conf)._subparsers._group_actions[0]
    dos_system = SYSTEMS["dos"]
    extra = parser(dos_system, settings(dos_system))._subparsers._group_actions[0]
    for name, c in extra.choices.items():  # what only DOS has
        if name not in commands.choices:
            commands.choices[name] = c
            commands._choices_actions += [x for x in extra._choices_actions if x.dest == name]
        for act in c._actions:
            if act.help == argparse.SUPPRESS or not act.option_strings:
                continue
            if name == "pack" or act.option_strings[0] not in commands.choices[name]._option_string_actions:
                act.help += " (DOS only)"
                if name != "pack":
                    commands.choices[name]._actions.append(act)
    names = "\n".join(f"  {c.dest:<11} {c.help}" for c in commands._choices_actions if c.dest != "revert")
    choices = {n: c for n, c in commands.choices.items() if n not in ("revert", "config", "favorites")}
    output = "write one file per system: txt, json or csv makes <system>_<command>.txt and so on"
    for c in choices.values():
        for act in c._actions:
            if act.dest == "output":
                act.help = output
    return f"commands:\n{names}\n\noptions, and the commands that take them:\n{all_options(choices, leave_out)}"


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
                     "Only duplicates, organize, zip and\n"
                     "revert can change the collection, all other commands just read it."),
        epilog=f"examples:\n"
               f"  python3 {script} copy                     preview copying the top 100\n"
               f"  python3 {script} copy --apply             copy the top 100\n"
               f"  python3 {script} copy --top 400 --apply   copy the most popular 400\n"
               f"  python3 {script} copy --title \"Name\"      preview copying one game\n"
               f"  python3 {script} search part of a name    where a game is, and in which versions\n"
               f"  python3 {script} prune --top 400          preview moving out all other games\n"
               f"  python3 {script} undo --apply             put the games that were moved out back\n"
               f"  python3 {script} list --top 100           show the top 100 and what you have\n"
               f"  python3 {script} list --in-src            top 100 games you could still copy\n"
               f"  python3 {script} missing --top 200        top 200 games the collection lacks\n"
               f"  python3 {script} missing -o json          write them to {shown}_missing.json\n"
               f"  python3 {script} favorites add \"Name\"    always copy this game, and never prune it\n"
               + (f"  python3 {script} copy --target dosbox --dst ~/dosgames   unzipped games for DOSBox\n"
                  f"  python3 {script} zip                      preview storing the collection as one zip per game\n"
                  f"  python3 {script} pack ~/in ~/out          preview packing a whole folder\n\n" if system.packed else
               f"  python3 {script} duplicates               find games you have twice\n"
               f"  python3 {script} organize                 sort the collection into region folders\n"
               f"  python3 {script} organize --src /mixed --layout \"Games/{{region}}\"   split one mixed folder\n"
               f"  python3 {script} zip                      preview zipping all unzipped games\n\n") +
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

    c = command("copy", "copy games from the collection to RomM", src=True, top=100,
                apply="really copy (without this it is a preview)")
    c.add_argument("--prefer", metavar="REGIONS", default=conf["prefer"], help="region order, best first")
    c.add_argument("--title", action="append", metavar="NAME",
                   help="copy this game instead of the list, repeat it for more games")
    c.add_argument("--incomplete", action="store_true", help="also copy games with missing discs")
    c.add_argument("--target", choices=tuple(TARGETS), default=conf["target"],
                   help="where the games have to run. romm: in the browser, so a copy for all systems leaves out the "
                        "ones that RomM cannot play. all: also the systems that RomM can only store. retroarch and "
                        "dosbox: these need --dst with a full path. DOS games get the form that the target needs")
    if system.packed:
        c.add_argument("--for", dest="target", choices=tuple(dos.ENGINES), default=argparse.SUPPRESS,
                       help=argparse.SUPPRESS)  # the name of --target in older versions
        c.add_argument("--no-autostart", action="store_true",
                       help="always show the menu, even if the game has a dosbox.bat")
        c.add_argument("--removed", metavar="DIR", default=conf["removed"],
                       help="where games in RomM go when a packed version replaces them")
    c.add_argument("--extra", metavar="FILE", help="text file with more titles to copy, one per line")
    c.add_argument("--max-gb", type=float, metavar="GB", help="choose at most this much")
    c.add_argument("--keep-free", type=float, metavar="PERCENT", default=conf["keep_free"],
                   help="part of the disk to leave free")
    c.add_argument("--owner", metavar="UID:GID", default=conf["owner"], help="owner of the copies when run as root")

    c = command("prune", "move games that are not on the list out of RomM", src=True, top=PRUNE_TOP,
                apply="really move (without this it is a preview)")
    c.add_argument("--keep", metavar="FILE",
                   help="text file with more titles to keep, one per line. Favorites are always kept")
    c.add_argument("--not-in-src", action="store_true",
                   help="also move games that the collection does not have")
    c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games are moved to")

    c = command("undo", "put the games that prune moved out back into RomM", out=False,
                apply="really move (without this it is a preview)")
    c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games were moved to")

    c = command("list", "show the ranked list and where each game is", src=True, top=100)
    c.add_argument("--missing", action="store_true",
                   help="show only games that are in neither place, or incomplete in the collection")
    c.add_argument("--in-src", action="store_true", help="show only games that are in the collection, but not in RomM")
    c.add_argument("--in-dst", action="store_true", help="show only games that are in RomM")

    c = command("missing", "show the games on the list that the collection does not have",
                src=True, dst=False, top=100)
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

    c = command("search", "search for a game in the collection, in RomM and on the list", src=True)
    c.add_argument("text", nargs="+", help="part of the title, such as: final fantasy 7")

    command("check", "find problems in the collection: missing discs or tracks, empty files, wrong region folder",
            src=True, dst=False)

    c = command("revert", "undo what duplicates, organize or zip did", dst=False, out=False,
                apply="really move (without this it is a preview)")
    c.add_argument("log", help="the log file that the command wrote")
    for name in set(sub.choices) - commands_of(system):  # not for this system
        del sub.choices[name]
        sub._choices_actions = [x for x in sub._choices_actions if x.dest != name]
    if system.packed or system.codes:
        # Region and missing discs mean nothing for DOS and arcade games.
        for name, flags in (("copy", ("--prefer", "--incomplete")), ("missing", ("--region",))):
            for act in [x for x in sub.choices[name]._actions if set(flags) & set(x.option_strings)]:
                act.help = argparse.SUPPRESS
    p.epilog = "\n".join(x for x in p.epilog.split("\n") if not (
        (m := re.match(rf"  python3 {re.escape(script)} (\w+)", x)) and m.group(1) not in commands_of(system)))
    options = all_options(sub.choices)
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


def load_list(system: System, top):
    if top < 1:
        fail("--top must be 1 or more")
    games = ranked_list(system)
    if len(games) < top < sys.maxsize:
        print(f"The {system.title} list has {len(games)} games, so all of them are used.")
    return games[:top]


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
    games = [(rank, names, bool(starred & {core.key(n) for n in names}))
             for rank, names in enumerate(load_list(system, top), 1)]
    first = [(rank, names, True) for rank, names in mine if rank is None or rank > top]
    return first + games, f"top {len(games)}" + (
        f" and {len(first)} favorite{'s' if len(first) > 1 else ''}" if first else "")


def edit_favorites(system, a, conf):
    file, mine = favorites_file(system), favorites(system)
    if a.action == "list":
        for rank, names in mine:
            print(f"{names[0]}  [{f'number {rank} on the list' if rank else 'not on the list'}]")
        if not mine:
            print(f"No favorites yet. Add one: python3 {script_for(system)} favorites add \"Name of the game\"")
        return 0
    lines = file.read_text(encoding="utf-8").splitlines() if file.is_file() else [
        f"# {system.title}: copy always takes these games and prune always keeps them. One per line."]
    ranked, problems, changed = ranked_list(system), 0, False
    for title in a.title:
        k = core.key(title)
        if not k or "\n" in title or title.lstrip().startswith("#"):
            fail("give the title of a game")
        names = next((g for g in ranked if k in map(core.key, g)), None)
        keys = {k, *map(core.key, names or [])}
        there = [x for x in lines if x.strip() and not x.lstrip().startswith("#")
                 and keys & {core.key(n) for n in x.split("|")}]
        if a.action == "remove":
            lines = [x for x in lines if x not in there]
            print(f"removed: {there[0]}" if there else f"not a favorite: {title}")
            problems += not there
        elif there:
            print(f"already a favorite: {there[0]}")
        elif names or a.anyway:
            there = [(names or [title.strip()])[0]]
            lines += there
            print(f"added: {there[0]}")
        else:
            near = [g[0] for g in ranked if any(core.matches(title, n) for n in g)][:8] or \
                difflib.get_close_matches(title, [g[0] for g in ranked], 5, 0.7)
            print(f"not on the list, so not added: {title}" + (f"\n  similar: {'; '.join(near)}" if near else "") +
                  "\n  To add it as it is, use --anyway")
            problems, there = problems + 1, []
            continue
        changed = changed or bool(there)
    if changed:
        new = not file.exists()
        file.parent.mkdir(exist_ok=True)
        file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if new and hasattr(os, "geteuid") and os.geteuid() == 0:
            home = ROOT.stat()  # made with sudo: give it to the owner of the scripts
            for p in (file.parent, file):
                os.chown(p, home.st_uid, home.st_gid)
    return 1 if problems else 0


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


def read_source(system, src):
    print(f"Collection: {src}")
    games = core.index(src, system)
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
    games = read_source(system, src)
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
    room = disk.free - disk.total * a.keep_free / 100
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
    stays = list_keys(system, PRUNE_TOP) | {core.key(n) for _, names in favorites(system) for n in names}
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
        print("\nPreview only, nothing was copied. Add --apply to copy.")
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
        in_src = set(read_source(system, src))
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
        moved = move(go, away)
        print(f"{moved} moved to {away}\nThe space is only free after you delete that folder yourself.")
    elif go:
        print(f"\nPreview only, nothing was moved. Add --apply to move them to {away}")
        print(f"To keep a game: python3 {script_for(system)} favorites add \"Name of the game\"")
    write_output(a.output, rows, [f"{r['status']}: {r['file']}" for r in rows], {"system": system.name, "top": min(a.top, len(ranked_list(system)))})
    return 0


def move(paths, folder):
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
    return moved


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
        print(f"\n{move(back, dst)} put back in {dst}")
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
    print(f"To put them back: python3 {script_for(system)} revert {log.relative_to(ROOT)} --apply")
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
    if not system.zip and not system.packed:
        print(f"{system.title} games are not zipped: an emulator has to unpack the whole game before it starts.\n"
              f"These formats are already small or ready to play: {', '.join(f[1:] for f in system.formats[:3])}.")
        return 0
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
              f"To go back: python3 {script_for(system)} revert {log.relative_to(ROOT)} --apply")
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


def revert(system, a, conf):
    log = Path(a.log) if Path(a.log).is_file() else ROOT / a.log
    if not log.is_file():
        fail(f"log not found: {a.log}")
    moves = [(old, new) for old, new in col.read_log(log) if old.exists()]
    for old, new in moves:
        print(new)
    if a.apply and moves:
        return carry_out(system, "revert", moves)
    print(f"\n{len(moves)} files " + ("to move back. Add --apply to do it." if moves else "to move back."))
    return 0


COMMANDS = {"copy": copy, "prune": prune, "undo": undo, "list": show, "search": search, "missing": missing,
            "duplicates": duplicates, "organize": organize, "zip": zip_games, "check": check, "revert": revert,
            "favorites": edit_favorites,
            "config": config, "pack": lambda system, a, conf: dos.pack(a)}


def main(name, argv=None, script=None):
    """Run one command for one system. script is how the help calls it, if that is not about this system."""
    system = SYSTEMS[name]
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
