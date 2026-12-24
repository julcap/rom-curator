"""Pack DOS games so that RomM's browser player can start them. See docs/DOS.md."""
import os
import sys
import tempfile
import zipfile
from pathlib import Path

from . import core

PLAYABLE = (".exe", ".com", ".bat", ".iso", ".cue", ".chd", ".img", ".ima", ".vhd")
IGNORE = {".ds_store", "thumbs.db", "desktop.ini", "@eadir", "__macosx"}


def folder_files(folder):
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.lower() not in IGNORE)
        for f in sorted(files):
            if f.lower() not in IGNORE and not f.startswith("._"):
                path = Path(root) / f
                yield path, path.relative_to(folder).as_posix()


def inspect(game):
    """How a game is stored: (state, starts by itself, why not). The state is packed, loose or bad."""
    try:
        if game.is_dir():
            names = [n.lower() for _, n in folder_files(game)]
        else:
            with zipfile.ZipFile(game) as z:
                names = [n.lower() for n in z.namelist() if not n.endswith("/")]
    except (zipfile.BadZipFile, OSError) as e:
        return "bad", False, f"cannot read it ({e})"
    if game.is_file() and len(names) == 1 and names[0].endswith(".zip"):
        return "packed", False, ""
    if not any(n.endswith(PLAYABLE) for n in names):
        kinds = sorted({Path(n).suffix or "(none)" for n in names})[:6]
        return "bad", False, f"no DOS program inside, found {' '.join(kinds) or 'nothing'}"
    return "loose", game.is_dir() and "dosbox.bat" in names and "autoboot.dbp" not in names, ""


def write(game, part, title, autostart):
    """Put the game in a zip inside a zip, as the file part."""
    with tempfile.TemporaryDirectory(dir=part.parent, prefix=".pack") as tmp:
        inner = game
        if game.is_dir():
            inner = Path(tmp) / "inner.zip"
            with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
                for path, name in folder_files(game):
                    z.write(path, name)
                if autostart:
                    z.writestr("AUTOBOOT.DBP", "C:\\DOSBOX.BAT\r\n")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, strict_timestamps=False) as z:
            z.write(inner, f"{title}.zip")


def pack(a):
    src, out = Path(a.source).expanduser().resolve(), Path(a.target).expanduser().resolve()
    if not src.is_dir():
        sys.exit(f"Error: folder not found: {src}")
    if out == src or src in out.parents:
        sys.exit("Error: the output folder must be outside the source folder")
    if a.apply:
        out.mkdir(parents=True, exist_ok=True)
    done = auto = skipped = 0
    for game in core.dos_games(src):
        if a.limit is not None and done >= a.limit:
            break
        title = game.name[: -len(game.suffix)] if game.suffix.lower() in (".pc", ".zip") else game.name
        target = out / f"{title}.zip"
        state, start, reason = inspect(game)
        start = start and not a.no_autostart
        if target.exists():
            reason = "already in the output folder"
        elif state == "packed":
            reason = "already packed"
        elif state == "loose" and a.apply:
            part = out / f".{title}.part"
            try:
                write(game, part, title, start)
                part.rename(target)
            except OSError as e:
                reason = f"cannot read or write it ({e})"
            finally:
                if part.exists():
                    part.unlink()
        if reason:
            skipped += 1
            print(f"skip  {game.name}: {reason}")
        else:
            done += 1
            auto += start
            print(f"{'ok' if a.apply else 'pack':<5} {game.name}" + ("  (starts by itself)" if start else ""))
    print(f"\n{done} {'packed' if a.apply else 'to pack'} ({auto} start by themselves), {skipped} skipped.")
    print(f"Output: {out}" if a.apply else "Preview only, nothing was written. Add --apply to pack.")
    return 0
