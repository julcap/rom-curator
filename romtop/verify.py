"""Compare games with the checksums of good dumps: No Intro for cartridges, Redump for discs."""
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path

from . import core
from . import tools

SOURCE = "https://raw.githubusercontent.com/libretro/libretro-database/master/metadat/"
SHEETS = (".cue", ".gdi", ".ccd", ".m3u", ".txt", ".sub")
DOLPHIN = (".rvz", ".wia", ".gcz", ".wbfs", ".ciso")
BLOCK = 1 << 20
SIDE = r"\s*\(Side \w+\)"

GOOD, INTACT, NAME, UNKNOWN, BROKEN, SKIPPED = "good", "intact", "wrong name", "unknown", "broken", "not checked"
MEANING = {
    GOOD: "the same as the official dump",
    INTACT: "not damaged, but this kind of file cannot be compared",
    NAME: "a good dump, but the file has the name of another game or region",
    UNKNOWN: "not on the list: changed, translated, or another dump",
    BROKEN: "damaged or not complete",
    SKIPPED: "this kind of file cannot be checked here",
}


class Broken(Exception):
    pass


class Skip(Exception):
    pass


def download(system, folder):
    """Get the lists of checksums. This is the only thing in romtop that goes online."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in system.dats:
        url = SOURCE + urllib.parse.quote(name + ".dat")
        target = folder / (name.replace("/", " - ") + ".dat")
        with urllib.request.urlopen(url, timeout=60) as r:
            data = r.read()
        if b"crc" not in data:
            raise OSError(f"no checksums in {url}")
        part = target.with_name(f".{target.name}.part")
        part.write_bytes(data)
        part.replace(target)
        print(f"Downloaded: {target.name} ({len(data) / 1e6:.1f} MB)")


def read_dats(folder):
    """All checksums in the dat files of a folder: (checksum, size) to the names of the files.

    Reads the format of the libretro database, and the xml files of No Intro and Redump."""
    found = defaultdict(list)
    for file in sorted(folder.glob("*.dat")) + sorted(folder.glob("*.xml")):
        text = file.read_text(encoding="utf-8", errors="replace")
        if text.lstrip("\ufeff \r\n\t").startswith("<"):
            roms = [(r.get("name", ""), r.get("size", "0"), r.get("crc") or "") for r in ET.fromstring(text).iter("rom")]
        else:
            roms = re.findall(r'rom \( name "(.*?)" size (\d+)(?: date \S+)? crc ([0-9A-Fa-f]{8})', text)
        for name, size, crc in roms:
            if crc and size.isdigit():
                found[crc.upper().zfill(8), int(size)].append(name)
    return found


def crc_of(blocks):
    crc = size = 0
    for b in blocks:
        crc, size = zlib.crc32(b, crc), size + len(b)
    return f"{crc:08X}", size


def blocks(fh):
    return iter(lambda: fh.read(BLOCK), b"")


def variants(system, data):
    """Other forms of a cartridge file: without the header that some files have, or with swapped bytes."""
    if data[:4] == b"NES\x1a":
        yield data[16:]
    if system.name == "snes" and len(data) % 1024 == 512:
        yield data[512:]
    if data[:4] == b"LYNX":
        yield data[64:]
    if data[1:10] == b"ATARI7800":
        yield data[128:]
    if system.name == "n64" and data[:4] in (b"\x37\x80\x40\x12", b"\x40\x12\x37\x80"):
        out = bytearray(len(data))
        if data[0] == 0x37:
            out[0::2], out[1::2] = data[1::2], data[0::2]
        else:
            for i in range(4):
                out[i::4] = data[3 - i::4]
        yield bytes(out)


def cso_blocks(fh):
    """A compressed PSP disc: an index, and then blocks that are packed or not."""
    head = fh.read(24)
    if head[:4] != b"CISO":
        raise Broken("not a cso file inside")
    total, block, shift = int.from_bytes(head[8:16], "little"), int.from_bytes(head[16:20], "little"), head[21]
    if not block or not total:
        raise Broken("the start of the file is damaged")
    count = (total + block - 1) // block
    index = fh.read(4 * (count + 1))
    places = [int.from_bytes(index[i:i + 4], "little") for i in range(0, len(index), 4)]
    if len(places) != count + 1:
        raise Broken("the file stops too early")
    for i, (a, b) in enumerate(zip(places, places[1:])):
        start, end = (a & 0x7FFFFFFF) << shift, (b & 0x7FFFFFFF) << shift
        fh.seek(start)
        data = fh.read(end - start)
        want = min(block, total - i * block)
        yield data[:want] if a >> 31 else zlib.decompressobj(-15).decompress(data, want)


def packed(system, path, quick):
    """The files in a zip or 7z, each as (name, [(checksum, size)...])."""
    if path.suffix.lower() == ".7z":
        if not tools.available("7z"):
            raise Skip(str(tools.Missing("7z")))
        try:
            listing = tools.run("7z", "l", "-slt", "-ba", "--", path)
            if not quick:
                tools.run("7z", "t", "--", path)
        except OSError as e:
            raise Broken(str(e))
        out = []
        for part in re.split(r"\n\s*\n", listing.replace("\r", "")):
            row = dict(re.findall(r"^(\w+) = (.*)$", part, re.M))
            if row.get("CRC"):
                out.append((row["Path"], [(row["CRC"].upper(), int(row["Size"]))]))
        return out
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                sums = [(f"{info.CRC:08X}", info.file_size)]
                small = system.zip and info.file_size <= 1 << 27
                if not quick or small and info.file_size % 1024:  # it can have a header
                    with z.open(info) as fh:
                        if small:
                            sums += [crc_of([v]) for v in variants(system, fh.read())]
                        else:
                            for _ in blocks(fh):
                                pass  # reading it to the end checks it
                out.append((info.filename, sums))
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as e:
        raise Broken(f"cannot unpack it ({e})")
    return out


def checksums(system, unit, quick=False):
    """What is in a game, as [(name, [(checksum, size)...])], or None if it is whole but has no checksum to compare."""
    if unit.broken:
        raise Broken("a file that belongs to it is missing")
    path, ext = unit.path, unit.ext
    if path.is_dir():
        raise Skip("a folder has no checksum")
    if not path.stat().st_size:
        raise Broken("the file is empty")
    if ext in (".zip", ".7z"):
        out = [x for x in packed(system, path, quick) if not x[0].lower().endswith(SHEETS)]
        if not out:
            raise Broken("there is no game in it")
        return out if system.dats else None
    if ext == ".chd":
        if not tools.available("chdman"):
            raise Skip(str(tools.Missing("chdman")))
        if not quick:
            try:
                tools.run("chdman", "verify", "-i", path)
            except OSError as e:
                raise Broken(str(e))
        else:
            raise Skip("quick does not read chd files")
        return None
    if ext in DOLPHIN:
        if not tools.available("dolphin-tool"):
            raise Skip(str(tools.Missing("dolphin-tool")))
        if quick:
            raise Skip("quick does not read disc images")
        try:
            crc = re.search(r"\b([0-9a-fA-F]{8})\b", tools.run("dolphin-tool", "verify", "-i", path, "-a", "crc32"))
        except OSError as e:
            raise Broken(str(e))
        if not crc:
            raise Broken("the Dolphin tool cannot read it")
        return [(path.name, [(crc[1].upper(), 0)])]
    if ext in (".pbp", ".cdi", ".dsi"):
        raise Skip(f"there are no official checksums for {ext[1:]} files")
    out = []
    for f in unit.files:
        if f.suffix.lower() in SHEETS:
            continue
        with open(f, "rb") as fh:
            if ext == ".cso":
                try:
                    out.append((f.name, [crc_of(cso_blocks(fh))]))
                except zlib.error as e:
                    raise Broken(f"cannot unpack it ({e})")
            elif system.zip and f.stat().st_size <= 1 << 27:
                data = fh.read()
                out.append((f.name, [crc_of([d]) for d in (data, *variants(system, data))]))
            else:
                out.append((f.name, [crc_of(blocks(fh))]))
    return out if system.dats else None


class Results:
    """What was found before, so that files that did not change are not read again."""

    def __init__(self, file):
        self.file, self.new = file, 0
        try:
            self.rows = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.rows = {}

    @staticmethod
    def stamp(unit):
        s = [f.stat() for f in unit.files]
        return [sum(x.st_size for x in s), max(int(x.st_mtime) for x in s)]

    def get(self, unit, quick):
        row = self.rows.get(str(unit.path))
        if row and row["stamp"] == self.stamp(unit) and (quick or not row["quick"]):
            return row
        return None

    def add(self, unit, quick, **row):
        self.rows[str(unit.path)] = {"stamp": self.stamp(unit), "quick": quick, **row}
        self.new += 1

    def save(self):
        if self.new:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            part = self.file.with_name(f".{self.file.name}.part")
            part.write_text(json.dumps(self.rows, ensure_ascii=False), encoding="utf-8")
            part.replace(self.file)
            self.new = 0


def read(system, unit, quick, results):
    """Read a game, or use what is known about it. Files that could not be checked are tried again next time."""
    row = results.get(unit, quick)
    if row:
        return row
    try:
        found = checksums(system, unit, quick)
        results.add(unit, quick, sums=found, broken="")
    except Broken as e:
        results.add(unit, quick, sums=None, broken=str(e))
    return results.rows[str(unit.path)]


def judge(system, unit, row, known, by_crc, listed):
    """(status, what about it, the official name if there is one). listed: every file name on the official list."""
    if row["broken"]:
        return BROKEN, row["broken"], ""
    if row["sums"] is None:
        return INTACT, "", ""
    names, absent = [], []
    for file, sums in row["sums"]:
        hit = next((known.get((crc, size)) if size else by_crc.get(crc) for crc, size in sums
                    if (known.get((crc, size)) if size else by_crc.get(crc))), None)
        if hit:
            names.append(hit)
        elif Path(file).name in listed:
            return UNKNOWN, "", ""  # the list has this file, with another content
        else:
            absent.append(file)
    if not names:
        return UNKNOWN, "", ""
    # Some lists have only one side of a disk. The others are fine then, if they are named as a side of the same disk.
    sides = {re.sub(SIDE, "", Path(n).stem) for hit in names for n in hit}
    if any(not re.search(SIDE, f) or re.sub(SIDE, "", Path(f).stem) not in sides for f in absent):
        return UNKNOWN, "", ""
    note = f"the list does not have {', '.join(absent)}" if absent else ""
    titles = [re.sub(r"\s*\(Track \d+\)", "", Path(n).stem if re.search(r"\.\w{1,4}$", n) else n) for n in names[0]]
    stem = unit.path.stem
    if not re.search(SIDE, stem):
        titles = [re.sub(SIDE, "", t) for t in titles]
    if stem in titles:
        return GOOD, note, stem

    def same(title):
        a, b = core.split_disc(title), core.split_disc(stem)
        return core.key(a[1]) == core.key(b[1]) and (a[0] == b[0] or not system.discs) and \
            core.regions(title) in (core.regions(stem), unit.regions)

    if any(map(same, titles)):
        return GOOD, note, next(filter(same, titles))
    return NAME, f"this is {titles[0]}", titles[0]


def broken_files(file):
    """The games that verify found to be broken, and that did not change since."""
    results = Results(file)
    out = set()
    for path, row in results.rows.items():
        if row["broken"]:
            try:
                s = os.stat(path)
            except OSError:
                continue
            if row["stamp"][1] >= int(s.st_mtime):
                out.add(path)
    return out
