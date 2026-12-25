"""Changing config.ini one line at a time, so that comments and other lines stay as they are."""
import configparser
import os
import re
from pathlib import Path
from typing import Dict, Optional

IN_COLLECTION, IN_DESTINATION = "collection folders", "destination folders"
# Names from before the settings were neutral. They still work, and set or unset replaces them.
OLD_SETTINGS = {"rom_destination": "romm"}
OLD_SECTIONS = {IN_DESTINATION: "romm folders"}
HEADER = "# Your own settings. See config.example.ini for what each one means.\n"

# Setting, what to type after the option, help, and whether it can be shared by all systems.
SETTINGS = (
    ("src", "DIR", "games folder: a full path, or a path inside the collection folder", False),
    ("dst", "DIR", "where the games of this system go: a full path, or a path inside rom_destination", False),
    ("collection", "DIR", "base folder of the collection", True),
    ("layout", "LAYOUT", "where the games are in a system folder: Games/{region}, Games, {region} or .", True),
    ("rom_destination", "DIR", "base folder where the games go, such as the RomM library", True),
    ("target", "TARGET", "what copy for all systems takes. romm: only what RomM plays in the browser. all: every system. "
     "Not set: the same as romm", True),
    ("removed", "DIR", "where prune moves games to", True),
    ("to_delete", "DIR", "where duplicates moves extra copies to, and zip the originals", True),
    ("owner", "UID:GID", "owner of the copies when run as root", True),
    ("keep_free", "PERCENT", "part of the disk to leave free", True),
    ("prefer", "REGIONS", "region order, best first, separated by commas", True),
    ("collection_folders", "NAMES", "names of the system folder in the collection, separated by commas", False),
    ("destination_folders", "NAMES", "names of the system folder in rom_destination, separated by commas", False),
)


def flag(name: str) -> str:
    return "--" + name.replace("_", "-")


def place(name: str, system: Optional[str]):
    """The section and the key of a setting in config.ini. No system means all systems."""
    if name == "collection_folders":
        return IN_COLLECTION, system
    if name == "destination_folders":
        return IN_DESTINATION, system
    return system or "DEFAULT", name


def read(path: Path) -> configparser.ConfigParser:
    """Only what the file itself says, with DEFAULT as an ordinary section."""
    conf = configparser.ConfigParser(default_section="\0", interpolation=None)
    conf.read(path, encoding="utf-8")
    for new, old in OLD_SECTIONS.items():
        if conf.has_section(old):
            conf.read_dict({new: {**conf[old], **(conf[new] if conf.has_section(new) else {})}})
            conf.remove_section(old)
    for section in conf.sections():
        for new, old in OLD_SETTINGS.items():
            if conf.has_option(section, old):
                conf[section].setdefault(new, conf[section][old])
                conf.remove_option(section, old)
    return conf


def old_names(path: Path):
    """The old names that the file still uses, each with the new one."""
    conf = configparser.ConfigParser(default_section="\0", interpolation=None)
    conf.read(path, encoding="utf-8")
    return [(f"[{old}]", f"[{new}]") for new, old in OLD_SECTIONS.items() if conf.has_section(old)] + \
        [(old, new) for new, old in OLD_SETTINGS.items() if any(conf.has_option(s, old) for s in conf.sections())]


def edit(text: str, section: str, key: str, value: Optional[str]) -> str:
    """Set one line, or remove it if the value is None."""
    lines = text.splitlines()
    start = next((i for i, x in enumerate(lines) if x.strip() == f"[{section}]"), None)
    if start is None:
        if value is None:
            return text
        return text.rstrip("\n") + ("\n\n" if text.strip() else "") + f"[{section}]\n{key} = {value}\n"
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"\[.+\]", lines[i])), len(lines))
    last = start
    for i in range(start + 1, end):
        m = re.match(r"([^\s#;=:][^=:]*?)\s*[=:]", lines[i])
        if not m:
            continue
        stop = i + 1
        while stop < end and re.match(r"\s+\S", lines[stop]):  # a value that goes on in the next lines
            stop += 1
        if m.group(1).lower() == key.lower():
            lines[i:stop] = [] if value is None else [f"{key} = {value}"]
            return "\n".join(lines) + "\n"
        last = stop - 1
    if value is not None:
        lines.insert(last + 1, f"{key} = {value}")
    return "\n".join(lines) + "\n"


def write(path: Path, changes: Dict[tuple, Optional[str]]):
    """Make all changes at once, and only if the result reads back as intended."""
    new = not path.exists()
    text = HEADER if new else path.read_text(encoding="utf-8")
    for (section, key), value in changes.items():
        text = edit(text, section, key, value)
        if section in OLD_SECTIONS:
            text = edit(text, OLD_SECTIONS[section], key, None)
        if key in OLD_SETTINGS:
            text = edit(text, section, OLD_SETTINGS[key], None)
    check = configparser.ConfigParser(default_section="\0", interpolation=None)
    check.read_string(text)
    for (section, key), value in changes.items():
        if check.get(section, key, fallback=None) != value:
            raise ValueError(f"could not change {key} in {path}. Please edit the file yourself.")
    path.write_text(text, encoding="utf-8")
    if new and hasattr(os, "geteuid") and os.geteuid() == 0:
        home = path.parent.stat()  # made with sudo: give it to the owner of the scripts
        os.chown(path, home.st_uid, home.st_gid)
