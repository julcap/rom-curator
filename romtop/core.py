"""Reading collections, matching titles, choosing versions. Nothing here changes files."""
import os
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .systems import System

ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8",
         "ix": "9", "xi": "11", "xii": "12", "xiii": "13"}
SMALL_WORDS = {"the", "a", "an", "and", "of"}

# Never a finished, original release for this system.
JUNK = re.compile(r"\((?:[^)]*\b)?(demo|beta|proto|prototype|sample|preview|taikenban|pirate|"
                  r"aftermarket|hack|bios|conversion|kiosk|track \d+)\b[^)]*\)|^\[bios\]|\[b\d*\]", re.I)
# Usable, but an original release is better.
REISSUE = re.compile(r"\((?:[^)]*\b)?(unl|virtual console|switch|evercade|collection|steam|mini|"
                     r"alt|promo|np|sega channel|classics?|limited run)\b[^)]*\)", re.I)
DISC = re.compile(r"[\s_\-]*[\(\[]?\b(?:disc|disk|cd)[\s_]*([1-9]|[a-d])\b(?:\s*of\s*\d+)?[^)\]]*[\)\]]?", re.I)
REV = re.compile(r"\((?:rev|v)\s*([0-9a-z.]+)\)", re.I)

SHORT = {"u": "usa", "us": "usa", "ue": "usa", "uj": "usa", "ntsc-u": "usa", "ntsc-us": "usa",
         "e": "europe", "eu": "europe", "eur": "europe", "pal": "europe",
         "j": "japan", "jp": "japan", "jpn": "japan", "ju": "japan", "je": "japan", "ntsc-j": "japan",
         "w": "world", "k": "korea", "kr": "korea"}
# Region folders in the collection are named like the regions in the file names.
REGION_FOLDERS = {r.lower(): r for r in (
    "USA", "World", "Europe", "UK", "United Kingdom", "Australia", "Canada", "Japan", "Asia", "Korea",
    "China", "Taiwan", "Hong Kong", "India", "Brazil", "Latin America", "Mexico", "Germany", "France",
    "Spain", "Italy", "Netherlands", "Belgium", "Austria", "Switzerland", "Portugal", "Greece", "Ireland",
    "Scandinavia", "Sweden", "Norway", "Denmark", "Finland", "Poland", "Russia", "New Zealand",
    "South Africa", "Unknown")}
REGIONS = tuple(r for r in REGION_FOLDERS if r != "unknown")
ENGLISH = {"usa", "world", "europe", "uk", "united kingdom", "australia", "canada", "ireland", "new zealand", "unknown"}

# GameCube and Wii: six characters, the fourth is the region.
DISC_ID = re.compile(r"[\[(]([A-Z0-9]{3}([A-Z])[A-Z0-9]{2})[\])]")
DISC_REGION = {"E": "USA", "P": "Europe", "X": "Europe", "Y": "Europe", "J": "Japan", "K": "Korea", "U": "Australia",
               "D": "Germany", "F": "France", "I": "Italy", "S": "Spain", "R": "Russia", "W": "Taiwan"}
# Wii U and Switch: sixteen characters, which also say if it is a game, an update or DLC.
TITLE_ID = re.compile(r"[\[(]([0-9A-F]{16})[\])]", re.I)
ADDON = re.compile(r"[\[(](?![^\])]*(?:\+|\bbase\b))[^\])]*\b(?:update|upd|dlc|patch)\b[^\])]*[\])]", re.I)
ADDON_FOLDER = re.compile(r"^[_ ]*(updates?|dlcs?|patches)$", re.I)
PACKAGE = re.compile(r"\s*\[[^\]]*\b(?:NSP|NSZ|XCI|XCZ|WUX|WUD|WUA)\b[^\]]*\]", re.I)


def is_addon(path: Path, system: System) -> bool:
    """Updates and DLC carry the name of the game, but they are not the game."""
    if system.ids != "title":
        return False
    m = TITLE_ID.search(path.stem)
    if m:
        t = m.group(1).lower()
        return not t.endswith("000") if t.startswith("01") else t.startswith(("0005000e", "0005000c"))
    return bool(ADDON.search(path.stem) or ADDON_FOLDER.match(path.parent.name))


def label(path: Path, top: Path, system: System) -> Tuple[str, bool]:
    """The name to read title and region from, and whether it had to come from the folder."""
    stem, from_folder = re.sub(r"\.nkit$", "", path.stem, flags=re.I), False
    folder = path.parent.name if path.parent != top else ""
    if system.ids == "disc":
        if re.fullmatch(r"[A-Z0-9]{6}", stem) and stem in folder:
            title = re.sub(rf"^{stem}_|\s*[\[(]{stem}[\])]", "", folder).strip()
            stem, from_folder = f"{title} [{stem}]", True
        m = DISC_ID.search(stem)
        if m and m.group(2) in DISC_REGION and regions(stem) == ("unknown",):
            stem += f" ({DISC_REGION[m.group(2)]})"
    elif system.ids == "title":
        if PACKAGE.search(folder) and not TITLE_ID.search(stem):
            title = PACKAGE.sub("", folder).replace("_", " ").strip()
            if title and key(title) != key(stem):
                stem, from_folder = title, True
        stem = re.sub(r"\[([^\]]*)\]", lambda t: f"({t[1]})" if regions(f"({t[1]})") != ("unknown",) else t[0], stem)
    return stem, from_folder


def key(title: str) -> str:
    """Compare titles without caring about case, punctuation, tags or word order of 'The'."""
    text = unicodedata.normalize("NFKD", re.sub("[™®©]", "", title)).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", text).replace("&", " and ").replace("'", "")
    words = [ROMAN.get(w, w) for w in re.split(r"[^a-z0-9]+", text) if w]
    return "".join([w for w in words if w not in SMALL_WORDS] or words)


def matches(query: str, name: str) -> bool:
    """Search: every word has to be the start of a word in the name, or the whole text is somewhere in it."""
    if key(query) and key(query) in key(name):
        return True
    words = [key(w) for w in re.split(r"[^\w']+", name) if key(w)]
    wanted = [key(w) for w in re.split(r"[^\w']+", query) if key(w) and w.lower() not in SMALL_WORDS]
    return bool(wanted) and all(any(w == q or (w.startswith(q) and not q.isdigit()) for w in words) for q in wanted)


def regions(name: str, folder: str = "") -> Tuple[str, ...]:
    for tag in re.findall(r"\(([^)]*)\)", name):
        found = [SHORT.get(p, p) for p in (x.strip().lower() for x in tag.split(","))]
        found = [p for p in found if p in REGIONS]
        if found:
            return tuple(found)
    match = [r for r in REGIONS if re.search(rf"\b{r}\b", folder.lower())]
    return tuple(match) or ("unknown",)


def split_disc(stem: str) -> Tuple[int, str]:
    """Return the disc number (0 if none) and the name without the disc part."""
    m = DISC.search(stem)
    if not m:
        return 0, stem
    d = m.group(1).lower()
    tail = stem[m.end():].strip()
    if re.fullmatch(r"\([^)]*\)", tail) and regions(tail) == ("unknown",):
        tail = ""  # the name of a disc, such as "(Leon)"
    return (int(d) if d.isdigit() else ord(d) - 96), f"{stem[:m.start()]} {tail}"


@dataclass
class Item:
    path: Path
    disc: int
    order: tuple  # higher is better
    name: str
    save_as: str = ""  # a better file name, if the file itself has none


@dataclass
class Choice:
    name: str
    regions: Tuple[str, ...]
    files: List[Path]
    discs: int
    incomplete: bool
    size: int = field(default=0)
    save_as: str = ""

    @property
    def english(self) -> bool:
        return bool(ENGLISH & set(self.regions))


def walk(folder: Path):
    """Like os.walk, but a folder that cannot be read is an error, so games are never overlooked."""
    def stop(e):
        if not (isinstance(e, FileNotFoundError) and Path(e.filename) == Path(folder)):
            raise e
    for root, dirs, files in os.walk(folder, onerror=stop):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "@", "#", "_")))
        yield root, dirs, files


def dos_title(path: Path) -> str:
    """Alone_In_The_Dark.pc is Alone In The Dark."""
    name = re.sub(r"\.(pc|zip)$", "", path.name, flags=re.I)
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip()


def dos_games(folder: Path):
    """DOS games are zips, folders called Game.pc, or folders with a program directly in them."""
    for root, dirs, files in walk(folder):
        here = Path(root)
        zips = [f for f in files if f.lower().endswith(".zip")]
        # A folder full of games can have a loose program in it too. That does not make it a game.
        many = (any(d.lower().endswith(".pc") for d in dirs) or len(zips) > 2 or len(dirs) > 15
                or here.name.lower() in ("games", "dos", *REGION_FOLDERS))
        program = any(f.lower().endswith((".exe", ".com", ".bat")) for f in files)
        if here != folder and (here.suffix.lower() == ".pc" or (program and not many)):
            dirs[:] = []
            yield here
            continue
        for f in sorted(files):
            if f.lower().endswith(".zip") and not f.startswith("."):
                yield here / f


def tree_size(path: Path) -> int:
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return path.stat().st_size


Index = Dict[str, Dict[tuple, List[Item]]]


def index(folder: Path, system: System) -> Index:
    """Find every game below a folder: title key, then version, then files."""
    games: Index = defaultdict(lambda: defaultdict(list))
    if system.packed:
        for path in dos_games(folder):
            title = dos_title(path)
            if key(title) and not JUNK.search(title):
                order = (not REISSUE.search(title), "", 0, -len(title))
                games[key(title)][(regions(title), ".zip", str(path.parent))].append(
                    Item(path, 0, order, title, f"{title}.zip"))
        return games
    for root, dirs, files in walk(folder):
        for name in sorted(files):
            path = Path(root) / name
            ext = path.suffix.lower()
            if ext not in system.formats or name.startswith(".") or JUNK.search(name) or is_addon(path, system):
                continue
            stem, from_folder = label(path, folder, system)
            disc, clean = split_disc(stem) if system.discs else (0, stem)
            clean = re.sub(r"\s+", " ", REV.sub("", clean)).strip(" -_")
            k = key(clean)
            if not k:
                continue
            rel = path.relative_to(folder)
            home = rel.parent
            if len(home.parts) > 1 and key(split_disc(home.name)[1]) == k:
                home = home.parent  # the game has a folder of its own
            rev = REV.search(stem)
            order = (not REISSUE.search(stem), rev.group(1).lower() if rev else "", 
                     path.stat().st_size if from_folder else 0, -len(name))
            where = regions(stem, rel.parts[0] if len(rel.parts) > 1 else "")
            games[k][(where, ext, str(home))].append(
                Item(path, disc, order, clean, stem + ext if from_folder else ""))
    return games


def needed_files(path: Path) -> Optional[List[Path]]:
    """All files one disc needs, or None if one of them is missing."""
    ext = path.suffix.lower()
    if ext == ".wbfs":  # large games can be split: game.wbfs, game.wbf1, game.wbf2
        return [path] + sorted(p for p in path.parent.iterdir()
                               if p.stem == path.stem and re.fullmatch(r"\.wbf[1-9]", p.suffix, re.I))
    if ext in (".cue", ".gdi"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if ext == ".cue":
            pairs = re.findall(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', text, re.M | re.I)
        else:
            pairs = re.findall(r'^[ \t]*\d+[ \t]+\d+[ \t]+\d+[ \t]+\d+[ \t]+(?:"([^"]+)"|(\S+))', text, re.M)
        have = {p.name.lower(): p for p in path.parent.iterdir()}
        out = [path]
        for quoted, plain in pairs:
            f = have.get(re.split(r"[\\/]", quoted or plain)[-1].lower())
            if f is None:
                return None
            out.append(f)
        return out if len(out) > 1 else None
    if ext == ".ccd":
        out = [path] + [path.with_suffix(e) for e in (".img", ".sub") if path.with_suffix(e).exists()]
        return out if len(out) > 1 else None
    return [path]


def region_rank(where: Tuple[str, ...], prefer: List[str]) -> int:
    return min((prefer.index(r) for r in where if r in prefer), default=len(prefer))


def choose(versions: Dict[tuple, List[Item]], prefer: List[str], formats: Tuple[str, ...]) -> Optional[Choice]:
    """Best version: all discs, preferred region, original release, best format, newest revision."""
    options = []
    for (where, ext, _), items in versions.items():
        best: Dict[int, Item] = {}
        for it in items:
            if it.disc not in best or it.order > best[it.disc].order:
                best[it.disc] = it
        if len(best) > 1:
            best.pop(0, None)
        numbers = sorted(best)
        incomplete = numbers != [0] and (numbers != list(range(1, len(numbers) + 1)) or len(numbers) == 1)
        reissue = not all(i.order[0] for i in best.values())
        options.append(((incomplete, region_rank(where, prefer), reissue, formats.index(ext)), where, best))
    for rank, where, best in sorted(options, key=lambda o: o[0]):
        parts = [needed_files(best[n].path) for n in sorted(best)]
        if all(parts):
            files = list(dict.fromkeys(f for p in parts for f in p))
            return Choice(best[min(best)].name, where, files, len(best), rank[0],
                          sum(tree_size(f) for f in files), best[min(best)].save_as)
    return None


def read_list(path: Path) -> List[List[str]]:
    """One game per line, '|' between other names of the same game, '#' starts a comment."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append([n.strip() for n in line.split("|") if n.strip()])
    return out
