"""Help for the place in the command line where --help is, built from the parsers of the commands.

romtop.py --help                         the commands
romtop.py --system c64 --help            the commands for the Commodore 64
romtop.py --system c64 copy --help       the options of copy for the Commodore 64
romtop.py --system c64 copy --target --help   the values of --target
"""
import argparse
import configparser
import difflib
import re
import shlex
import shutil
import textwrap
from collections import Counter

from . import cli, core
from .systems import SYSTEMS

PICK = {"-s": "--system", "--system": "--system", "--skip": "--skip"}
WORDS = {"systems": "show the names of all systems, and which ones have their folders",
         "options": "show every option, and the commands that take it"}
ANY = "Name of the game"

# Examples per command: what it does, and the command. {title} becomes a game of the system, {words} the start of it.
# An example only shows if all its options are there for the chosen systems.
EXAMPLES = {
    "copy": (("Preview copying the top 100", "--top 100"),
             ("Really copy them", "--top 100 --apply"),
             ("Copy one game", "--title {title} --apply"),
             ("Take European versions first", "--prefer europe,usa,japan"),
             ("Unzipped games for DOSBox", "--target dosbox --dst ~/dosgames"),
             ("Games for RetroArch, in another folder", "--target retroarch --dst ~/retroarch")),
    "sync": (("Preview: copy the top 100, and move out the rest", "--top 100"),
             ("Really do it", "--top 100 --apply")),
    "prune": (("Preview moving out all games that are not in the top 400", "--top 400"),
              ("Really move them", "--top 400 --apply")),
    "remove": (("Preview taking one game out", "--title {title}"),
               ("Take it out, and never copy it again", "--title {title} --keep-out --apply")),
    "undo": (("Preview putting back what was moved out", ""), ("Really put it back", "--apply")),
    "list": (("The top 100, and where each game is", "--top 100"),
             ("Only the games you could still copy", "--top 100 --in-src")),
    "missing": (("What the collection lacks from the top 200", "--top 200"),
                ("Per region", "--top 200 --region usa,europe"),
                ("As a file", "--top 200 -o json")),
    "search": (("Find a game by the start of its words", "{words}"),),
    "duplicates": (("Show games that you have twice", ""), ("Also other revisions and editions", "--match loose"),
                   ("Move the extra copies away", "--apply")),
    "organize": (("Preview sorting the games into region folders", ""), ("Really sort them", "--apply"),
                 ("Split a mixed folder somewhere else", '--src /mnt/usb/mixed --layout "Games/{region}"')),
    "zip": (("Preview zipping the games that are not zipped", ""), ("Really zip them", "--apply")),
    "convert": (("Preview", ""), ("Try one game first", "--title {title} --apply"),
                ("The top 100 and your favorites", "--top 100 --apply")),
    "verify": (("The first time: get the checksums, and check the top 100", "--download --top 100"),
               ("Check everything", ""), ("Fast, but does not notice damage", "--quick"),
               ("Give files their official name", "--rename --apply")),
    "check": (("Look for problems", ""), ("Write them to a file", "-o txt")),
    "pack": (("Preview packing a folder", "~/dos ~/packed"), ("Really pack it", "~/dos ~/packed --apply")),
    "logs": (("Everything that was moved", ""), ("The files of one of them", "{log}")),
    "revert": (("Preview putting the files back", "{log}"), ("Really put them back", "{log} --apply")),
    "favorites list": (("Show them", ""),),
    "favorites add": (("Always copy this game, and never prune it", "{title}"),),
    "favorites remove": (("Take it off the favorites", "{title}"),),
    "config": (("Show the settings", ""), ("Change one", "set --prefer europe,usa"), ("Remove it again", "unset --prefer")),
    "config view": (("Show the settings", ""),),
    "config set": (("European versions first", "--prefer europe,usa"),
                   ("Where the collection is", "--collection /mnt/nas/Collection"),
                   ("Another games folder for this system", "--src Nintendo/SNES/Games")),
    "config unset": (("Use the shared or built in value again", "--prefer"),),
    "systems": (("All systems", ""),),
    "options": (("All options", ""),),
}

TARGETS = {
    "romm": "games for the browser player of RomM. Without --system, systems that it cannot play are left out",
    "all": "also the systems that RomM can only store",
    "retroarch": "games for RetroArch, one system at a time. Needs --dst with a full path",
    "dosbox": "unzipped DOS games for DOSBox. Needs --dst with a full path",
}
PATHS = (("a full path", "used as it is, such as /mnt/usb/games"),
         ("a relative path", "starts at {base} in config.ini, not at the folder you are in"))
VALUES = {  # the values of an option that has no fixed choices
    "layout": (("Games/{region}", "Games/USA, Games/Europe and so on"), ("Games", "all together in Games"),
               ("{region}", "USA, Europe and so on, directly in the system folder"),
               (".", "directly in the system folder")),
    "output": (("txt, json or csv", "makes a file per system in the current folder, such as snes_missing.txt"),
               ("a file name", "with one of those endings, such as ~/wanted.csv")),
    "top": (("a number", "such as 100: the first 100 games of the list"), ("all", "every game on the list")),
    "src": tuple((a, b.format(base="collection")) for a, b in PATHS),
    "dst": tuple((a, b.format(base="rom_destination")) for a, b in PATHS),
    "owner": (("UID:GID", "two numbers, such as 1000:1000"),),
    "keep_free": (("a number", "a percentage from 0 to 99"),),
    "max_gb": (("a number", "in GB, such as 50"),),
    "extra": (("a text file", "with one title per line"),),
    "keep": (("a text file", "with one title per line"),),
    "limit": (("a number", "such as 5"),),
    "collection_folders": (("names", "separated by commas. The first one that exists is used"),),
    "destination_folders": (("names", "separated by commas. The first one that exists is used"),),
}
CHOICES = {
    "target": TARGETS,
    "match": {"exact": "the same game, region and version, in another format or folder",
              "loose": "also other revisions, languages and editions from the same region",
              "content": "identical files under any name. Slow, because it reads the files"},
}
# Options whose text differs per command, described once for the list of all options.
GENERAL = {
    "--apply": "really do it (without this it is a preview)",
    "--title": "only this game, repeat it for more games",
    "--top": "how many games of the list to use, or all. Your favorites always come on top of that",
    "--to-delete": "where the originals or extra copies are moved to",
    "--removed": "where games go that leave RomM, and where undo takes them from",
    "--output": "write one file per system: txt, json or csv makes <system>_<command>.txt and so on",
}


def is_help(word):
    """-h, --help, and the shorter forms of --help that argparse takes too."""
    return word == "-h" or len(word) > 2 and "--help".startswith(word)


def asked(argv):
    return any(map(is_help, argv[:argv.index("--")] if "--" in argv else argv))


def width():
    return max(60, min(100, shutil.get_terminal_size().columns)) - 2


def wrap(text, indent=0):
    return textwrap.wrap(text, width(), initial_indent=" " * indent, subsequent_indent=" " * indent,
                         break_on_hyphens=False, break_long_words=False)


def table(rows, indent=2):
    """Two columns, with the second one wrapped."""
    rows = list(rows)
    size = min(30, max((len(a) for a, _ in rows), default=0)) + 2
    out = []
    for a, b in rows:
        text = textwrap.wrap(b, max(30, width() - indent - size), break_on_hyphens=False) or [""]
        if len(a) + 2 > size:
            out.append(" " * indent + a)
        else:
            out.append((" " * indent + a.ljust(size) + text.pop(0)).rstrip())
        out += [" " * (indent + size) + t for t in text]
    return out


def close(word, known):
    near = difflib.get_close_matches(word, list(known), 1)
    return f" Did you mean {near[0]}?" if near else ""


def sentence(text):
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


# What the parsers know

def conf_of(system):
    """The settings, or the built in ones if config.ini has a mistake. Help has to work then too."""
    try:
        return cli.settings(system)
    except (SystemExit, OSError):
        conf = configparser.ConfigParser(defaults=cli.DEFAULTS, interpolation=None)
        conf.add_section(system.name)
        return conf[system.name]


def subs(parser):
    """The commands or actions of a parser: {name: (parser, what it does)}"""
    for a in parser._actions:
        if isinstance(a, argparse._SubParsersAction):
            about = {x.dest: x.help for x in a._choices_actions}
            return {n: (p, about.get(n, "")) for n, p in a.choices.items()}
    return {}


def options_of(parser):
    return {a.option_strings[-1]: a for a in parser._actions
            if a.option_strings and a.dest != "help" and a.help != argparse.SUPPRESS}


def arguments_of(parser):
    return [a for a in parser._actions if not a.option_strings and not isinstance(a, argparse._SubParsersAction)]


def resolve(word, options):
    """The full name of an option, also for the beginning of it, as argparse does."""
    for flag, uses in options.items():
        act = next(iter(uses.values()))
        if word in act.option_strings:
            return flag
    found = [f for f in options if word.startswith("--") and len(word) > 2 and f.startswith(word)]
    return found[0] if len(found) == 1 else None


def merge(parsers, hidden=False):
    """The options of one command for more systems: {flag: {system: option}}, in the order of the parsers."""
    found = {}
    for n, p in parsers.items():
        for flag, act in options_of(p).items():
            found.setdefault(flag, {})[n] = act
        for act in p._actions if hidden else ():
            if act.option_strings and act.help == argparse.SUPPRESS:
                found.setdefault(act.option_strings[-1], {})[n] = act
    return found


def takes_value(act):
    return act.nargs != 0


def label(act):
    """Such as: -o, --output OUT"""
    value = (act.metavar or act.dest.upper()) if takes_value(act) else ""
    return ", ".join(act.option_strings) + (f" {value}" if value else "")


def default_of(uses):
    values = list(dict.fromkeys(str(a.default) for a in uses.values() if a.default not in (None, False, "", argparse.SUPPRESS)))
    return "" if not values else f" (default: {values[0]})" if len(values) == 1 else " (the default differs per system)"


def text_of(uses):
    """What an option does. If that differs per system, the text that fits most of them."""
    act = next(iter(uses.values()))
    if act.dest == "output" and len(uses) > 1:
        return GENERAL["--output"]
    return Counter((a.help or "").replace("%%", "%") for a in uses.values()).most_common(1)[0][0]


def choices_of(uses):
    return list(dict.fromkeys(c for a in uses.values() for c in a.choices or ()))


class Place:
    """Where in the command line the question is."""

    def __init__(self, chosen, start="", shared=False):
        self.chosen, self.start, self.shared = chosen, start, shared
        self.command = self.action = self.pending = None
        self.given, self.words, self.notes = [], [], []
        self.parsers = {}
        self.able = chosen
        self.trees = {n: cli.parser(SYSTEMS[n], conf_of(SYSTEMS[n])) for n in chosen}

    @property
    def one(self):
        return len(self.chosen) == 1

    def line(self, *more):
        """The command so far, to go on with."""
        return " ".join(filter(None, [f"python3 {cli.SCRIPT}", self.start, self.command, self.action, *more]))

    def so_far(self):
        return " ".join(shlex.join(g) for g in self.given) + "".join(" " + shlex.quote(w) for w in self.words)

    def options(self):
        """What can be used here. Some options are about one system, so they are not there for more."""
        every = merge(self.parsers)
        return every if self.one else {f: u for f, u in every.items() if f not in cli.ONE_SYSTEM}

    def read(self, words):
        """Follow the command line. --help is still in it, because its place says what it is about."""
        words = list(words)
        early = []
        while words and self.command is None:
            w = words.pop(0)
            if is_help(w):
                continue
            if w.startswith("-"):
                early.append(w.partition("=")[0])
                known = every_option(self.trees)
                flag = resolve(early[-1], known)
                if flag and "=" not in w and takes_value(next(iter(known[flag].values()))) and words \
                        and not words[0].startswith("-"):
                    words.pop(0)
                continue
            self.command = w
        for w in early:
            self.notes.append(belongs(w, self.trees) + " Give the command first.")
        if self.command is None:
            return self
        if self.command in WORDS:
            extra = [w for w in words if not is_help(w)]
            self.notes += [f"{self.command} takes no {w}." for w in extra]
            return self
        self.able = [n for n in self.chosen if self.command in subs(self.trees[n])]
        if not self.able:
            cli.unknown_command(self.command, self.chosen)
        self.parsers = {n: subs(self.trees[n])[self.command][0] for n in self.able}
        if self.shared and self.command == "config":
            self.parsers = {self.able[0]: cli.shared_config()}
        self.read_action(words)
        self.read_options(words)
        return self

    def read_action(self, words):
        actions = subs(next(iter(self.parsers.values())))
        at = next((i for i, w in enumerate(words) if not w.startswith("-")), None)
        if not actions or at is None:
            return
        word = words.pop(at)
        if word not in actions:
            cli.fail(f"unknown action: {word}.{close(word, actions)}\n{self.command} has: {', '.join(actions)}")
        self.action = word
        self.parsers = {n: subs(p)[word][0] for n, p in self.parsers.items()}

    def read_options(self, words):
        every, here = merge(self.parsers), self.options()
        while words:
            w = words.pop(0)
            if is_help(w):
                continue
            if w == "--":
                self.words += words
                break
            if not w.startswith("-") or w == "-":
                self.words.append(w)
                continue
            name, equals, value = w.partition("=")
            flag = resolve(name, every)
            if not flag:
                self.notes.append(cli.not_an_option(name, self.command, self.able, self.action))
                continue
            if flag not in here:
                self.notes.append(f"{flag} is for one system. Choose it with --system.")
            act = next(iter(every[flag].values()))
            if not takes_value(act):
                self.given.append([flag])
                continue
            if not equals:
                if not words or words[0].startswith("-") and len(words[0]) > 1:
                    if not words or is_help(words[0]):
                        self.pending = self.pending or flag
                    else:
                        self.notes.append(f"{flag} needs a value.")
                    continue
                value = words.pop(0)
            self.given.append([flag, value])
            self.notes += filter(None, [wrong_value(flag, value, every[flag])])
        if self.words and not any(map(arguments_of, self.parsers.values())):
            self.notes.append(f"{' '.join(self.words)} does not belong here. Names with spaces need quotes.")
            self.words = []


def wrong_value(flag, value, uses):
    known = choices_of(uses)
    if known and value not in known:
        return f"{flag} cannot be {value}. It can be: {', '.join(known)}."
    act = next(iter(uses.values()))
    if act.type:
        try:
            act.type(value)
        except (ValueError, TypeError, argparse.ArgumentTypeError):
            return f"{flag} cannot be {value}. To see what it can be: {flag} --help"
    return ""


def every_option(trees):
    """All options of all commands: {flag: {command: option}}"""
    found = {}
    for tree in trees.values():
        for command, (p, _) in subs(tree).items():
            for flag, act in options_of(p).items():
                found.setdefault(flag, {}).setdefault(command, act)
    return found


def belongs(word, trees):
    """Which commands take an option."""
    known = every_option(trees)
    flag = resolve(word, known)
    if not flag:
        return f"unknown option: {word}.{close(word, [*known, *PICK])}"
    return f"{flag} is an option of: {', '.join(known[flag])}."


def fit(argv, chosen):
    """The command line for each system. An option that a system does not have is left out for that one.

    Returns {system: line} and {option: the systems without it}. Stops if no system has an option, before
    anything runs."""
    parsers = {n: found[argv[0]][0] for n in chosen for found in [subs(cli.parser(SYSTEMS[n], cli.settings(SYSTEMS[n])))]
               if argv[0] in found}
    every, first = merge(parsers, hidden=True), next(iter(parsers.values()))
    lines, without, words = {n: [argv[0]] for n in parsers}, {}, list(argv[1:])
    if subs(first):  # config and favorites are the same for every system
        return {n: list(argv) for n in parsers}, {}
    while words:
        w = words.pop(0)
        if w == "--" or not w.startswith("-") or len(w) < 2:
            rest, words = ([w, *words], []) if w == "--" else ([w], words)
            for line in lines.values():
                line += rest
            continue
        name, equals, _ = w.partition("=")
        flag = resolve(name, every)
        if not flag:
            if name.startswith("-o"):  # -ojson
                for line in lines.values():
                    line.append(w)
                continue
            first.error(cli.not_an_option(name, argv[0], list(parsers)))
        part = [w]
        if not equals and takes_value(next(iter(every[flag].values()))) and words and not words[0].startswith("-"):
            part.append(words.pop(0))
        for n, line in lines.items():
            if n in every[flag]:
                line += part
            else:
                without.setdefault(flag, []).append(n)
    return lines, without


# What is shown

def show(chosen, start="", words=(), waiting=None, shared=False):
    """Print the help for one place in the command line.

    chosen are the systems, start is how they were chosen, such as --system nes,snes, words is the rest of the
    line, waiting is --system or --skip if it has no names yet, shared says that no system was chosen."""
    place = Place(chosen, start, shared).read(words)
    if waiting:
        lines = system_names(place, waiting)
    elif place.command is None:
        lines = commands(place)
    elif place.command in WORDS:
        lines = word(place)
    elif place.pending:
        lines = one_option(place, place.pending)
    else:
        lines = one_command(place)
    notes = [x for n in dict.fromkeys(place.notes) for x in wrap(f"Note: {n}")]
    text = "\n".join([*notes, "", *lines] if notes else lines)
    print(re.sub(r"\n{3,}", "\n\n", text).rstrip())
    return 0


def about_systems(place):
    names = place.able
    if place.one:
        return [f"System: {SYSTEMS[names[0]].title}", ""]
    if place.shared and len(names) == len(place.chosen):
        return []
    text = ", ".join(names) if len(names) <= 12 else f"{len(names)} systems"
    out = wrap(f"Systems: {text}")
    if len(names) < len(place.chosen):
        out += wrap(f"Not for: {', '.join(n for n in place.chosen if n not in names)}")
    return [*out, ""]


def samples(place):
    """A title, the first words of it, and the name of a log, to use in examples."""
    title = sample(SYSTEMS[place.able[0]]) if place.one else ANY
    words = " ".join(re.sub(r"[^\w ]", "", title).lower().split()[:2]) if place.one else "mega man"
    return title, words, (logs(place.chosen) or ["NAME"])[0]


def needed(place, but=None):
    """What this command cannot do without and is not in the line yet, as an example: options and words."""
    title, words, log = samples(place)
    first, given = next(iter(place.parsers.values())), {g[0] for g in place.given}
    out = [f'{f} "{title}"' for f, a in options_of(first).items() if a.required and f not in given and f != but]
    if not place.words:
        out += [{"text": words, "log": log, "title": f'"{title}"', "source": "~/dos", "target": "~/packed"}[a.dest]
                for a in arguments_of(first) if a.nargs != "?"]
    return " ".join(out)


def examples(place):
    path = " ".join(filter(None, [place.command, place.action]))
    here = place.options()
    title, words, log = samples(place)
    out = []
    for text, line in EXAMPLES.get(path, ()):
        flags = re.findall(r"(?<!\S)(--?[a-z][a-z-]*)", line)
        if place.command in ("config",) and not place.action:
            usable = True
        else:
            usable = all(resolve(f, here) for f in flags)
        target = re.search(r"--target (\w+)", line)
        if target and usable:
            usable = target[1] in choices_of(here["--target"])
        if usable:
            line = line.replace("{title}", f'"{title}"').replace("{words}", words).replace("{log}", log)
            out += [f"  # {text}", f"  {place.line(line)}", ""]
    return ["Examples:", *out] if out else []


def games_of(system):
    try:
        return cli.ranked_list(system)
    except (SystemExit, OSError):  # help has to work without the list too
        return []


def sample(system):
    """A game of this system that needs no special quotes."""
    return next((g[0] for g in games_of(system) if re.fullmatch(r"[\w ',.&-]+", g[0])), ANY)


def logs(systems):
    """The names of the newest logs. Only reads the names, so that help never waits for a disk."""
    found = []
    for p in (cli.ROOT / "logs").glob("*.jsonl"):
        m = cli.LOG_NAME.match(p.stem)
        if m and m[2] in systems:
            found.append((m.groups()[2:], p.stem))
    return [stem for _, stem in sorted(found, reverse=True)]


def option_lines(options, able):
    """Each option with its text, and for which of the systems it is."""
    lines = []
    for flag, uses in options.items():
        act = next(iter(uses.values()))
        required = "(required) " if act.required else ""
        lines.append(f"  {label(act)}")
        text = required + text_of(uses)
        if choices_of(uses):
            text += f". One of: {', '.join(choices_of(uses))}"
        lines += wrap(text + default_of(uses), 6)
        if len(uses) < len(able):
            lines += wrap(cli.only_for(uses, able), 6)
    return lines


def one_command(place):
    first = next(iter(place.parsers.values()))
    text = sentence(cli.convert_text(place.able)) if place.command == "convert" else first.description
    lines = [*wrap(text), "", *about_systems(place), *examples(place)]
    actions = subs(first)
    if actions:
        lines += ["Actions:", *table((n, about) for n, (_, about) in actions.items()), ""]
        if place.command == "favorites" and not place.one:
            lines += ["add and remove are for one system. Choose it with --system.", ""]
    arguments = arguments_of(first)
    if arguments:
        lines += ["Arguments:", *table(((a.metavar or a.dest).upper(), a.help or "") for a in arguments), ""]
        if any(a.dest == "log" for a in arguments):
            found = logs(place.chosen)[:5]
            lines += ["The newest logs:", *(f"  {n}" for n in found), ""] if found else ["There are no logs yet.", ""]
    here = place.options()
    used = {g[0] for g in place.given}
    repeat = {f for f, u in here.items() if isinstance(next(iter(u.values())), argparse._AppendAction)}
    rest = {f: u for f, u in here.items() if f not in used or f in repeat}
    if used or place.words:
        lines += ["In your command already:", f"  {place.so_far().strip()}", ""]
    if rest:
        lines += ["Options that you can add:" if used else "Options:", *option_lines(rest, list(place.parsers)), ""]
    hidden = [f for f in merge(place.parsers) if f not in here]
    if hidden:
        lines += [*wrap(f"With one system, chosen with --system, also: {', '.join(hidden)}"), ""]
    lines += ["Usage:", f"  {place.line(*usage(place, actions, arguments, rest))}", ""]
    return lines + hints(place, actions, rest)


def usage(place, actions, arguments, rest):
    out = [place.so_far().strip()]
    if actions:
        out.append("[ACTION]" if place.command == "config" else "ACTION")
    if not place.words:
        for a in arguments:
            name = (a.metavar or a.dest).upper()
            out.append(f"[{name}]" if a.nargs == "?" else f"{name} [{name} ...]" if a.nargs == "+" else name)
    used = {g[0] for g in place.given}
    out += [label(a) for f, u in rest.items() for a in [next(iter(u.values()))] if a.required and f not in used]
    return out + (["[options]"] if rest else [])


def hints(place, actions, rest):
    lines = []
    if actions:
        name = "set" if "set" in actions else "add"
        lines.append((place.line(name, "--help"), f"more about {name}"))
    more = next((f for f in ("--target", "--match", "--prefer", "--layout", "--top", *rest)
                 if f in rest and takes_value(next(iter(rest[f].values())))), None)
    if more:
        lines.append((place.line(place.so_far().strip(), more, "--help"), f"what {more} can be. This works for every option"))
    if place.command not in ("config", "logs", "revert") and (len(place.chosen) > 1):
        lines.append((f"python3 {cli.SCRIPT} --system {place.able[0]} {place.command} --help", "for one system"))
    out = more_help(lines)
    if "--apply" in rest and not place.pending:
        out += ["", "It is a preview until you add --apply."]
    return out


def more_help(rows):
    return ["More help:", *(x for command, text in rows for x in (f"  # {sentence(text)}", f"  {command}"))] if rows else []


def one_option(place, flag):
    """What an option is, and which values it can have."""
    uses = merge(place.parsers)[flag]
    act = next(iter(uses.values()))
    lines = [f"{label(act)}", *wrap(sentence(text_of(uses)), 2), "", *about_systems(place)]
    if act.required:
        lines += ["This option is required.", ""]
    if len(uses) < len(place.parsers):
        lines += [*wrap(sentence(cli.only_for(uses, list(place.parsers)))), ""]
    values = values_of(place, act.dest, uses)
    if values:
        lines += ["Values:", *table(values), ""]
    if act.dest in ("prefer", "region"):
        lines += ["Regions, separated by commas and the best one first:" if act.dest == "prefer" else
                  "Regions, separated by commas:", *wrap(", ".join([*core.REGIONS, "unknown"]), 2), ""]
    count = len(games_of(SYSTEMS[place.able[0]])) if act.dest == "top" and place.one else 0
    if count:
        lines += [f"The list of {SYSTEMS[place.able[0]].title} has {count:,} games.", ""]
    if act.dest == "title":
        lines += ["It has to be the whole title, in quotes, but without the region. To find it:",
                  f"  {' '.join(filter(None, ['python3', cli.SCRIPT, place.start]))} search part of the title", ""]
    default = default_of(uses)
    if default:
        lines += [sentence(default.strip(" ()")), ""]
    value = example_value(act.dest, uses, place)
    before, also = place.so_far().strip(), needed(place, flag)
    lines += ["Usage:", f"  {place.line(before, flag, act.metavar or act.dest.upper(), '[options]')}", ""]
    if value:
        # words come first, because an option with a value can come after them, but not in between
        lines += ["Example:", f"  {place.line(also, before, flag, value)}", ""]
    return lines + more_help([(place.line(before, "--help"), "all options")])


def values_of(place, dest, uses):
    known = choices_of(uses)
    if known:
        return [(c, CHOICES.get(dest, {}).get(c, "")) for c in known]
    if dest == "target":  # config set only takes these
        return [(c, TARGETS[c]) for c in ("romm", "all")]
    return VALUES.get(dest, ())


def example_value(dest, uses, place):
    known = choices_of(uses)
    if known:
        return known[min(1, len(known) - 1)]
    if dest == "title":
        return f'"{sample(SYSTEMS[place.able[0]]) if place.one else ANY}"'
    return {"top": "200", "prefer": "europe,usa,japan", "region": "usa,europe", "layout": '"Games/{region}"', "output": "json",
            "owner": "1000:1000", "keep_free": "10", "max_gb": "50", "target": "all", "limit": "5"}.get(dest, "")


def system_names(place, waiting):
    """The names for --system and --skip. After a command only the ones that have it."""
    text = "only these systems, in this order" if waiting == "--system" else "all systems except these"
    names = place.able
    lines = [f"{'-s, ' if waiting == '--system' else ''}{waiting} NAMES", f"  {sentence(text)}",
             "  One or more names, separated by commas.", ""]
    lines += [f"Systems that have {place.command}:" if len(names) < len(SYSTEMS) and place.command else "Systems:",
              *table((n, SYSTEMS[n].title) for n in names), ""]
    path = " ".join(filter(None, [place.command, place.action])) or "copy"
    some = ",".join(names[:2])
    return lines + ["Example:", f"  python3 {cli.SCRIPT} {waiting} {some} {path}", "", *more_help(
        [(f"python3 {cli.SCRIPT} --system {names[0]}{' ' + path if place.command else ''} --help",
          f"what you can do for {SYSTEMS[names[0]].title}")])]


def commands(place):
    """All commands, for all or for the chosen systems."""
    found = {}
    for n, tree in place.trees.items():
        for command, (_, text) in subs(tree).items():
            found.setdefault(command, (text, []))[1].append(n)
    lines = ["Fill RomM with the best games of each system, and manage the collection.",
             "Commands that move, copy or change games are a preview until you add --apply.", ""]
    if place.one:
        lines = [*about_systems(place), *wrap(cli.about(SYSTEMS[place.chosen[0]])), ""]
    elif place.start:
        lines = about_systems(place)
    for title, group in cli.GROUPS:
        rows = []
        for c in group:
            if c in found:
                text, have = found[c]
                if c == "convert":
                    text = cli.convert_text(have)
                about = cli.only_for(have, place.chosen)
                rows.append((c, text + (f" ({about})" if about and len(about) < 100 else "")))
        if rows:
            lines += [f"{title[0].upper()}{title[1:]}:", *table(rows), ""]
    lines += ["Other:", *table([*WORDS.items()]), ""]
    if not place.start:
        lines += ["Systems (without these, a command is for all systems):",
                  *table([("-s, --system NAMES", "only these, in this order, separated by commas"),
                          ("--skip NAMES", "all except these")]), ""]
    base = " ".join(filter(None, ["python3", cli.SCRIPT, place.start]))
    lines += ["Usage:", f"  {base}{'' if place.start else ' [--system NAMES]'} COMMAND [options]", ""]
    rows = [(f"{base} copy --help", "the options and examples of one command")]
    if not place.start:
        rows += [(f"python3 {cli.SCRIPT} --system snes --help", "what you can do for one system"),
                 (f"python3 {cli.SCRIPT} --system --help", "the names of the systems")]
    return lines + more_help([*rows, (f"{base} options", "every option of every command")])


def word(place):
    """Help for systems and options, that are no commands of a system."""
    text = {"systems": "Show the names of all systems, how many games are on their list, if the collection and RomM have "
                       "a folder for them, and which ones play in the browser.",
            "options": "Show every option, the commands that take it, and for which systems it is."}[place.command]
    return [*wrap(text), "", *examples(place), "Usage:", f"  {place.line()}"]


def all_options(chosen, start=""):
    """Every option once, with the commands that take it."""
    trees = {n: cli.parser(SYSTEMS[n], conf_of(SYSTEMS[n])) for n in chosen}
    found = {}
    for n, tree in trees.items():
        for command, (p, _) in subs(tree).items():
            for name, q in [(command, p), *((f"{command} {a}", x) for a, (x, _) in subs(p).items() if a != "unset")]:
                for flag, act in options_of(q).items():
                    if name == "config set":
                        found.setdefault(flag, {})
                    found.setdefault(flag, {}).setdefault(name, (act, []))[1].append(n)
    lines = [*wrap("Every option, the commands that take it, and the systems it is for if it is not for all of them. "
                   "Options of config set save the value for the next time."), ""]
    for flag, uses in found.items():
        act = next(iter(uses.values()))[0]
        lines.append(f"  {label(act)}")
        text = GENERAL.get(flag, act.help or "").replace("%%", "%")
        known = list(dict.fromkeys(c for a, _ in uses.values() for c in a.choices or ()))
        text += f". One of: {', '.join(known)}" if known else ""
        lines += wrap(text + cli.default_text({c: a for c, (a, _) in uses.items()}), 6)
        lines += wrap(f"used by: {', '.join(uses)}", 6)
        have = {n for _, names in uses.values() for n in names}
        might = [n for n in chosen if any(c.split()[0] in subs(trees[n]) for c in uses)]
        lines += wrap(cli.only_for(have, might), 6) if cli.only_for(have, might) else []
    if len(chosen) > 1:
        lines += ["", *wrap(f"Only if you choose one system: {', '.join(cli.ONE_SYSTEM)}, -o with a file name, and "
                            "favorites add and remove.")]
    base = " ".join(filter(None, ["python3", cli.SCRIPT, start]))
    print("\n".join([*lines, "", *more_help([(f"{base} copy --target --help", "more about one option")])]))
    return 0
