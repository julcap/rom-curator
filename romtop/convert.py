"""Turn disc images into the smaller form that emulators can play directly: chd or rvz."""
import re
import tempfile
import zipfile
from pathlib import Path

from . import collection as col
from . import tools

ARCHIVES = (".zip", ".7z")
# What each form is made with, and from which files.
FORMS = {
    "chd": ("chdman", (".cue", ".gdi", ".iso")),
    "rvz": ("dolphin-tool", (".iso", ".gcm", ".wbfs", ".gcz", ".wia", ".ciso")),
}
CD_SIZE = 900 * 10 ** 6  # an iso that is larger has to be a DVD


def reason_to_skip(unit, form):
    """Why a game is not converted, or an empty text."""
    if unit.ext == f".{form}":
        return "already"
    if unit.broken:
        return "a file that belongs to it is missing"
    if ".nkit" in unit.path.name.lower():
        return "nkit files are changed, so they cannot be converted safely"
    if unit.ext not in FORMS[form][1] + ARCHIVES:
        return f"cannot convert {unit.ext[1:]} files"
    if unit.path.with_name(f"{unit.path.stem}.{form}").exists():
        return f"there is a {form} already"
    return ""


def needs(units, form):
    """The programs that are needed for these games."""
    return [FORMS[form][0]] + (["7z"] if any(u.ext == ".7z" for u in units) else [])


def unpack(path, folder):
    if path.suffix.lower() == ".7z":
        tools.run("7z", "x", "-y", f"-o{folder}", "--", path)
        return
    try:
        with zipfile.ZipFile(path) as z:
            z.extractall(folder)  # keeps every file inside the folder
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        raise OSError(f"cannot unpack it ({e})")


def disc_in(folder, form):
    """The one disc image in an unpacked archive."""
    files = [p for p in sorted(folder.rglob("*")) if p.is_file() and not p.name.startswith("._")]
    for ext in FORMS[form][1]:
        found = [p for p in files if p.suffix.lower() == ext]
        if len(found) == 1:
            return found[0]
        if found:
            raise OSError(f"it has {len(found)} discs inside, unpack it first")
    raise OSError(f"there is no disc image in it that can become {form}")


def make(disc, form, out):
    """Convert, and prove that the result is the same game."""
    if form == "rvz":
        def digest(path):
            return re.findall(r"\b[0-9a-f]{40}\b", tools.run("dolphin-tool", "verify", "-i", path, "-a", "sha1"))

        tools.run("dolphin-tool", "convert", "-i", disc, "-o", out, "-f", "rvz", "-b", "131072", "-c", "zstd", "-l", "5")
        before = digest(disc)
        if not before or before != digest(out):
            raise OSError("the result is not the same as the original")
        return
    dvd = disc.suffix.lower() == ".iso" and disc.stat().st_size > CD_SIZE
    tools.run("chdman", "createdvd" if dvd else "createcd", "-i", disc, "-o", out)
    tools.run("chdman", "verify", "-i", out)


def convert(unit, form, src: Path, away: Path, log: Path):
    """Convert one game or disc. The originals move away only after the result was checked. Returns the new size."""
    final = unit.path.with_name(f"{unit.path.stem}.{form}")
    with tempfile.TemporaryDirectory(dir=unit.path.parent, prefix=".convert") as tmp:
        disc, out = unit.path, Path(tmp) / f"out.{form}"
        if unit.ext in ARCHIVES:
            folder = Path(tmp) / "files"
            folder.mkdir()
            unpack(unit.path, folder)
            disc = disc_in(folder, form)
        make(disc, form, out)
        moves = [(f, away / f.relative_to(src)) for f in unit.files]
        taken = next((n for _, n in moves if n.exists()), final if final.exists() else None)
        if taken:
            raise OSError(f"already exists: {taken}")
        size = out.stat().st_size
        col.swap(moves, out, final, log)
    return size
