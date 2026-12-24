"""Reading collections, matching titles, choosing versions. Nothing here changes files."""
import os
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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


def key(title: str) -> str:
    """Compare titles without caring about case, punctuation, tags or word order of 'The'."""
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", text).replace("&", " and ").replace("'", "")
    words = [ROMAN.get(w, w) for w in re.split(r"[^a-z0-9]+", text) if w]
    return "".join([w for w in words if w not in SMALL_WORDS] or words)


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


@dataclass
class Choice:
    name: str
    regions: Tuple[str, ...]
    files: List[Path]
    discs: int
    incomplete: bool
    size: int = field(default=0)

    @property
    def english(self) -> bool:
        return bool(ENGLISH & set(self.regions))


Index = Dict[str, Dict[tuple, List[Item]]]


def index(folder: Path, formats: Tuple[str, ...], discs: bool) -> Index:
    """Find every game below a folder: title key, then version, then files."""
    games: Index = defaultdict(lambda: defaultdict(list))
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "@", "#", "_")))
        for name in sorted(files):
            path = Path(root) / name
            stem, ext = path.stem, path.suffix.lower()
            if ext not in formats or name.startswith(".") or JUNK.search(name):
                continue
            disc, clean = split_disc(stem) if discs else (0, stem)
            clean = re.sub(r"\s+", " ", REV.sub("", clean)).strip(" -_")
            k = key(clean)
            if not k:
                continue
            rel = path.relative_to(folder)
            home = rel.parent
            if len(home.parts) > 1 and key(split_disc(home.name)[1]) == k:
                home = home.parent  # the game has a folder of its own
            rev = REV.search(stem)
            order = (not REISSUE.search(stem), rev.group(1).lower() if rev else "", -len(name))
            where = regions(stem, rel.parts[0] if len(rel.parts) > 1 else "")
            games[k][(where, ext, str(home))].append(Item(path, disc, order, clean))
    return games


def needed_files(path: Path) -> Optional[List[Path]]:
    """All files one disc needs, or None if one of them is missing."""
    ext = path.suffix.lower()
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
                          sum(f.stat().st_size for f in files))
    return None


def read_list(path: Path) -> List[List[str]]:
    """One game per line, '|' between other names of the same game, '#' starts a comment."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append([n.strip() for n in line.split("|") if n.strip()])
    return out
