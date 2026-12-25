"""Looking after the collection itself: what is missing, double, broken or in the wrong region folder."""
import hashlib
import json
import os
import re
import shutil
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Tuple

from . import core
from . import dos
from .systems import System

SHEETS = (".cue", ".gdi", ".ccd", ".wbfs")
TRACK = re.compile(r"\(track \d+\)|^track\s*\d+$", re.I)


@dataclass
class Unit:
    """One game file, or one disc with all the files that belong to it."""
    path: Path
    files: List[Path]
    key: str
    name: str
    regions: Tuple[str, ...]
    tagged: bool            # the region comes from the file name, not from the folder
    tags: FrozenSet[str]    # everything else in brackets: language, revision, edition and so on
    disc: int
    rev: str
    junk: bool              # beta, demo, hack and so on
    broken: bool            # files that belong to it are missing
    addon: bool = False     # an update or DLC
    title_id: str = ""
    vague: bool = False     # the file name says nothing, the title comes from the folder

    @property
    def ext(self):
        return self.path.suffix.lower()

    @property
    def size(self):
        return sum(core.tree_size(f) for f in self.files)


@dataclass
class Version:
    """One copy of a game: a single file, or all its discs in the same format."""
    units: List[Unit]
    rank: tuple = ()

    @property
    def discs(self):
        return sorted({u.disc for u in self.units})

    @property
    def complete(self):
        d = self.discs
        whole = d == [0] or (len(d) > 1 and d == list(range(1, len(d) + 1)))
        return whole and not any(u.broken for u in self.units)

    @property
    def size(self):
        return sum(u.size for u in self.units)

    @property
    def files(self):
        return list(dict.fromkeys(f for u in self.units for f in u.files))


def region_folder(regions: Tuple[str, ...]) -> str:
    return core.REGION_FOLDERS.get(regions[0], "Unknown")


def _tags(text: str, system: System) -> FrozenSet[str]:
    out, region_seen = set(), False
    for tag in re.findall(r"\(([^)]*)\)|\[([^\]]*)\]", text):
        t = re.sub(r"\s+", " ", (tag[0] or tag[1]).strip().lower())
        if not t or t == "!" or (system.ids == "title" and re.fullmatch(r"[0-9a-f]{16}|v0", t)):
            continue
        if system.ids == "disc" and core.DISC_ID.fullmatch(tag[0] and f"({tag[0]})" or f"[{tag[1]}]"):
            continue
        if not region_seen and core.regions(f"({t})") != ("unknown",):
            region_seen = True
            continue
        out.add(t)
    return frozenset(out)


def scan(src: Path, system: System, skip: Optional[Path] = None) -> Tuple[List[Unit], List[Path]]:
    """All games below a folder, plus disc tracks that belong to no game."""
    units, loose = [], []
    if system.packed:
        for path in core.dos_games(src):
            title = core.dos_title(path)
            where = core.regions(title)
            units.append(Unit(path=path, files=[path], key=core.key(title), name=title, regions=where,
                              tagged=where != ("unknown",), tags=_tags(title, system), disc=0, rev="",
                              junk=bool(core.JUNK.search(title)), broken=False))
        return units, loose
    for root, dirs, names in core.walk(src):
        here = Path(root)
        dirs[:] = [d for d in dirs if here / d != skip]
        rel = here.relative_to(src)
        files = sorted(here / n for n in names if not n.startswith("."))
        taken, sheets = set(), {}
        if system.discs:
            for f in files:
                if f.suffix.lower() in SHEETS:
                    sheets[f] = core.needed_files(f)
                    taken.update((sheets[f] or [])[1:])
            for ccd in [f for f in sheets if f.suffix.lower() == ".ccd" and sheets[f]]:
                for cue in [f for f in sheets if f.stem == ccd.stem and f.suffix.lower() == ".cue"]:
                    sheets[ccd].append(cue)  # it describes the same image
                    taken.add(cue)
        for f in files:
            if f in taken or f.suffix.lower() not in system.formats:
                continue
            stem, vague = core.label(f, src, system)
            addon = core.is_addon(f, system)
            title_id = core.TITLE_ID.search(stem) if system.ids == "title" else None
            if system.discs and f not in sheets and TRACK.search(stem):
                loose.append(f)
                continue
            disc, clean = core.split_disc(stem) if system.discs else (0, stem)
            m = core.DISC.search(stem) if system.discs else None
            rev = core.REV.search(stem)
            tagged = core.regions(stem) != ("unknown",)
            name = re.sub(r"\s+", " ", core.REV.sub("", clean)).strip(" -_")
            units.append(Unit(
                path=f, files=(sheets.get(f) or [f]), key=core.key(name), name=name,
                regions=core.regions(stem, rel.parts[0] if rel.parts else ""), tagged=tagged,
                tags=_tags(stem[:m.start()] if m else stem, system), disc=disc, rev=rev.group(1).lower() if rev else "",
                junk=addon or bool(core.JUNK.search(f.name)), broken=f in sheets and sheets[f] is None,
                addon=addon, title_id=title_id.group(1).lower() if title_id else "",
                vague=vague and system.ids == "title"))
    return units, loose


def versions(units: List[Unit], src: Path, system: System) -> List[Version]:
    """Put the discs of a game together."""
    groups: Dict[tuple, List[Unit]] = defaultdict(list)
    for u in units:
        home = u.path.parent
        if home != src and core.key(core.split_disc(home.name)[1]) == u.key:
            home = home.parent
        single = u.path if u.disc == 0 else None
        groups[(u.key, u.regions, u.tags, u.ext, home, single)].append(u)
    out = []
    for group in groups.values():
        v = Version(group)
        u = group[0]
        top = u.path.relative_to(src).parts[0]
        v.rank = (v.complete, len(v.discs), -system.formats.index(u.ext) if u.ext in system.formats else 0,
                  not any(core.REISSUE.search(x.path.name) for x in group),
                  max(x.rev for x in group), top == region_folder(u.regions), -len(u.path.name))
        out.append(v)
    return out


@dataclass
class Double:
    keep: Version
    extra: List[Version]
    sure: bool     # False: a person has to look at it
    why: str = ""


def _spelling(v: Version) -> str:
    """The title with the marks that can make it another game, as in Zero 2 and Zero 2'."""
    title = re.sub(r"[\(\[].*", "", v.units[0].name.lower())
    return re.sub(r"[^a-z0-9'+!?]", "", re.sub(r"\b(the|a|an|and)\b|&", "", title))


def _doubles(group: List[Version]) -> Optional[Double]:
    if len(group) < 2:
        return None
    group = sorted(group, key=lambda v: v.rank, reverse=True)
    keep, extra = group[0], group[1:]
    why = ""
    if not keep.complete:
        why = "no complete copy"
    elif any(u.broken for v in extra for u in v.units):
        why = "a copy with missing tracks"
    elif any(u.vague for v in group for u in v.units):
        why = "the file names do not say what they are"
    elif len({u.title_id for v in group for u in v.units if u.title_id}) > 1:
        why = "the same name, but another ID"
    elif len({v.discs == [0] for v in group}) > 1:
        why = "one file against several discs"
    elif len({_spelling(v) for v in group}) > 1:
        why = "the names are not quite the same"
    return Double(keep, extra, not why, why)


def _digest(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def doubles(units: List[Unit], src: Path, system: System, match: str) -> List[Double]:
    found = versions([u for u in units if not u.junk], src, system)
    groups: Dict[tuple, List[Version]] = defaultdict(list)
    if match == "content":
        sizes: Dict[int, List[Version]] = defaultdict(list)
        for v in found:
            if len(v.files) == 1 and v.size:
                sizes[v.size].append(v)
        for same in sizes.values():
            if len(same) > 1:
                for v in same:
                    groups[(_digest(v.files[0]),)].append(v)
    else:
        for v in found:
            u = v.units[0]
            if match == "exact":
                groups[(u.key, tuple(sorted(u.regions)), u.tags)].append(v)
            else:
                groups[(u.key, region_folder(u.regions))].append(v)
    out = []
    for group in groups.values():
        d = _doubles(group)
        if d:
            if match == "content":
                same = {(v.units[0].key, region_folder(v.units[0].regions)) for v in group}
                d.sure = len(same) == 1
                d.why = "" if d.sure else "same content, other name or region"
            out.append(d)
    return sorted(out, key=lambda d: str(d.keep.units[0].path))


def own_games(units: List[Unit], base: Path) -> Tuple[List[Unit], List[str]]:
    """In a system folder, take loose games, region folders and folders of one game, and leave
    all others alone, because they can be emulators, BIOS files, updates and so on."""
    mine, other = [], set()
    for u in units:
        parts = u.path.relative_to(base).parts
        if len(parts) == 1 or parts[0].lower() in core.REGION_FOLDERS or \
                core.key(core.split_disc(parts[0])[1]) == u.key or core.PACKAGE.search(parts[0]):
            mine.append(u)
        else:
            other.add(parts[0])
    return mine, sorted(other)


def region_moves(units: List[Unit], src: Path, to: Optional[Path] = None) -> List[Tuple[Path, Path]]:
    """Where files have to go so that each game is in <to>/<first region in its name>."""
    to = to or src
    folders = {d.name.lower(): d.name for d in to.iterdir() if d.is_dir()} if to.is_dir() else {}
    # A disc with missing tracks stays where it is, so that its files are not split up.
    broken = {(u.path.parent, u.path.stem) for u in units if u.broken}
    # Updates and DLC stay with their game.
    games: Dict[Path, set] = defaultdict(set)
    for u in units:
        if not u.addon:
            games[u.path.parent].add(region_folder(u.regions) if u.tagged else "")
    out = []
    for u in units:
        if (u.path.parent, u.path.stem) in broken:
            continue
        parts = u.path.relative_to(src).parts
        inside = len(parts) > 1 and parts[0].lower() in core.REGION_FOLDERS
        here = core.REGION_FOLDERS[parts[0].lower()] if inside else ""
        if here and not u.tagged and to == src:
            continue  # no region in the name: trust the folder
        want = region_folder(u.regions) if u.tagged else here or "Unknown"
        if u.addon:
            # One region in the folder: go with the game. Otherwise only its own region counts.
            own = [src.joinpath(*parts[:n]) for n in range(len(parts) - 1, 1 if inside else 0, -1)]
            near = next((games[d] for d in own if d in games), set())
            if len(near) == 1:
                want = next(iter(near)) or here or "Unknown"
            elif not u.tagged:
                want = "" if to == src else here
            if not want:
                continue
        if to == src and here == want:
            continue
        target = to / folders.get(want.lower(), want)
        for f in u.files:
            rest = f.relative_to(src).parts[1 if inside else 0:]
            out.append((f, target.joinpath(*rest)))
    return list(dict.fromkeys(out))


def move_logged(moves: List[Tuple[Path, Path]], log: Path) -> Tuple[int, List[str]]:
    """Move files without ever overwriting, and write down each move so it can be reverted."""
    done, problems = 0, []
    for old, new in moves:
        try:
            if new.exists():
                raise OSError("the target already exists")
            new.parent.mkdir(parents=True, exist_ok=True)
            old.rename(new)
            write_log(log, [(old, new)])
            done += 1
        except OSError as e:
            problems.append(f"{old}: {e}")
    return done, problems


def write_log(log: Path, moves: List[Tuple[Path, Path]]):
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as fh:
        for old, new in moves:
            fh.write(json.dumps({"from": str(old), "to": str(new)}, ensure_ascii=False) + "\n")


def read_log(log: Path) -> List[Tuple[Path, Path]]:
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [(Path(r["to"]), Path(r["from"])) for r in reversed(rows)]


def swap(moves: List[Tuple[Path, Path]], part: Path, final: Path, log: Path):
    """Put a finished file in the place of the originals, which move away: (original, where it goes)."""
    before = moves[0][0].stat()
    os.chmod(part, before.st_mode & 0o666)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        os.chown(part, before.st_uid, before.st_gid)
    log.parent.mkdir(parents=True, exist_ok=True)
    part.rename(final)
    gone = []
    try:
        for old, new in moves:
            new.parent.mkdir(parents=True, exist_ok=True)
            old.rename(new)
            gone.append((old, new))
    except OSError:  # nothing is half done: everything goes back
        for old, new in reversed(gone):
            new.rename(old)
        final.unlink()
        raise
    # revert goes through this backwards: first the new file out of the way, then the originals back
    write_log(log, [*moves, (moves[0][1].with_name(final.name), final)])


def zip_dos(folder: Path, final: Path, away: Path, log: Path) -> int:
    """The same as zip_file, for a DOS game in a folder."""
    part = final.with_name(f".{final.name}.part")
    if final.exists() or away.exists():
        raise OSError(f"already exists: {final if final.exists() else away}")
    try:
        dos.zip_folder(folder, part)
        if not dos.same_content(folder, part):
            raise OSError("the zip is not the same as the folder")
        swap([(folder, away)], part, final, log)
    finally:
        if part.exists():
            part.unlink()
    return final.stat().st_size


def zip_file(path: Path, away: Path, log: Path) -> Tuple[int, int]:
    """Put one file in a zip next to it, compare the content, and only then move the original away."""
    final, part = path.with_suffix(".zip"), path.with_name(f".{path.stem}.zip.part")
    if final.exists() or away.exists():
        raise OSError(f"already exists: {final if final.exists() else away}")
    before = path.stat()
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=9, strict_timestamps=False) as z:
            z.write(path, path.name)
        with zipfile.ZipFile(part) as z, z.open(path.name) as packed, open(path, "rb") as original:
            while True:
                a, b = packed.read(1 << 20), original.read(1 << 20)
                if a != b:
                    raise OSError("the zip is not the same as the file")
                if not a:
                    break
        swap([(path, away)], part, final, log)
    finally:
        if part.exists():
            part.unlink()
    return before.st_size, final.stat().st_size
