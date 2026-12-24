"""Store DOS games in the form that an engine can start. See docs/DOS.md."""
import os
import shutil
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

from . import core

PLAYABLE = (".exe", ".com", ".bat", ".iso", ".cue", ".chd", ".img", ".ima", ".vhd")
IGNORE = {".ds_store", "thumbs.db", "desktop.ini", "@eadir", "__macosx"}
# The form each engine needs, in the words of inspect().
ENGINES = {"romm": "packed", "retroarch": "zip", "dosbox": "folder"}
START = ("AUTOBOOT.DBP", b"C:\\DOSBOX.BAT\r\n")


def folder_files(folder):
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.lower() not in IGNORE)
        for f in sorted(files):
            if f.lower() not in IGNORE and not f.startswith("._"):
                path = Path(root) / f
                yield path, path.relative_to(folder).as_posix()


def empty_folders(folder):
    """Some games need an empty folder, for example for saved games."""
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in IGNORE]
        if not dirs and not files and Path(root) != folder:
            yield Path(root), Path(root).relative_to(folder).as_posix()


def inspect(game):
    """How a game is stored: (state, starts by itself, why not).

    folder: files as they are. zip: a normal zip. packed: a zip inside a zip. bad: cannot be used."""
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
    return "folder" if game.is_dir() else "zip", "dosbox.bat" in names or "autoboot.dbp" in names, ""


def todo_note(state, engine):
    """What has to be done with a game before the engine can run it."""
    if state == ENGINES[engine]:
        return ""
    if engine == "romm":
        return "will be packed"
    if engine == "dosbox":
        return "will be unzipped"
    return "will be zipped" if state == "folder" else "will be unpacked once"


def zip_folder(folder, target, autostart=True):
    """Put a game folder in a normal zip, with the file that makes DOSBox Pure start dosbox.bat."""
    names = set()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        for path, name in folder_files(folder):
            if autostart or not (name.upper() == START[0] and path.read_bytes() == START[1]):
                z.write(path, name)
                names.add(name.lower())
        for path, name in empty_folders(folder):
            z.write(path, name)
        if autostart and "dosbox.bat" in names and START[0].lower() not in names:
            z.writestr(*START)


def same_content(folder, target):
    """Compare every file in the folder with the zip."""
    def ours(z, name):
        return name == START[0] and z.read(name) == START[1]

    with zipfile.ZipFile(target) as z:
        inside = {n for n in z.namelist() if not n.endswith("/")}
        for path, name in folder_files(folder):
            if name not in inside:
                return False
            inside.discard(name)
            with z.open(name) as a, open(path, "rb") as b:
                while True:
                    x, y = a.read(1 << 20), b.read(1 << 20)
                    if x != y:
                        return False
                    if not x:
                        break
        return all(ours(z, n) for n in inside)


def unzip(source, folder):
    """Unpack a normal zip. Names that point outside the folder are kept inside it."""
    folder.mkdir()
    with zipfile.ZipFile(source) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            target = folder.joinpath(*[p for p in name.split("/") if p not in ("", ".", "..")])
            if name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            if name == START[0] and z.read(info) == START[1]:
                continue  # added by zip_folder, and only DOSBox Pure needs it
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as a, open(target, "wb") as b:
                shutil.copyfileobj(a, b)
            try:
                when = time.mktime(info.date_time + (0, 0, -1))
                os.utime(target, (when, when))
            except (ValueError, OverflowError, OSError):
                pass  # a zip can have an impossible date


def build(game, part, title, engine, autostart=True):
    """Make the form that an engine needs, from any form the game is in, as the file or folder part."""
    try:
        state = inspect(game)[0]
        if state == "bad":
            raise OSError(inspect(game)[2])
        with tempfile.TemporaryDirectory(dir=part.parent, prefix=".pack") as tmp:
            plain = Path(tmp) / "plain.zip"
            if state == "packed" and engine == "romm":
                shutil.copyfile(game, part)
                return
            if engine == "dosbox" and state == "folder":
                shutil.copytree(game, part, ignore=lambda _, names: [n for n in names if n.lower() in IGNORE])
                return
            # first a normal zip
            if state == "folder":
                zip_folder(game, plain, autostart)
            elif state == "packed":
                with zipfile.ZipFile(game) as z, open(plain, "wb") as out:
                    with z.open(next(n for n in z.namelist() if not n.endswith("/"))) as inner:
                        shutil.copyfileobj(inner, out)
            else:
                shutil.copyfile(game, plain)
            if engine == "dosbox":
                unzip(plain, part)
                return
            if state != "folder":
                with zipfile.ZipFile(plain) as z:
                    names = {n.lower(): n for n in z.namelist()}
                    ours = START[0] in z.namelist() and z.read(START[0]) == START[1]
                if autostart and "dosbox.bat" in names and START[0].lower() not in names:
                    with zipfile.ZipFile(plain, "a", zipfile.ZIP_DEFLATED) as z:
                        z.writestr(*START)
                elif ours and not autostart:
                    unzip(plain, Path(tmp) / "files")
                    zip_folder(Path(tmp) / "files", plain, False)
            if engine == "retroarch":
                shutil.move(str(plain), str(part))
                return
            with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, strict_timestamps=False) as z:
                z.write(plain, f"{title}.zip")
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error) as e:
        raise OSError(f"cannot unpack it ({e})")


def unpacked_size(game):
    """The space a game needs as a folder."""
    if game.is_dir():
        return core.tree_size(game)
    with zipfile.ZipFile(game) as z:
        return sum(i.file_size for i in z.infolist())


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
        elif state != "bad" and a.apply:
            part = out / f".{title}.part"
            try:
                build(game, part, title, "romm", not a.no_autostart)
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
