"""Pack DOS games so that RomM's browser player can start them. See docs/DOS.md."""
import argparse
import os
import sys
import tempfile
import zipfile
from pathlib import Path

PLAYABLE = (".exe", ".com", ".bat", ".iso", ".cue", ".chd", ".img", ".ima", ".vhd")
IGNORE = {".ds_store", "thumbs.db", "desktop.ini", "@eadir", "__macosx"}


def parser():
    p = argparse.ArgumentParser(
        prog="dos.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Tools for DOS games in RomM.\n\nWhy this is needed is explained in docs/DOS.md.",
        epilog="examples:\n"
               "  python3 dos.py pack ~/dos ~/dos-packed                    preview\n"
               "  python3 dos.py pack ~/dos ~/dos-packed --limit 3 --apply  pack three games to test\n"
               "  python3 dos.py pack ~/dos ~/dos-packed --apply            pack all games\n\n"
               "options of pack:\n"
               "  --apply         really write the files (without this it is a preview)\n"
               "  --limit N       stop after N games, to test first\n"
               "  --no-autostart  always show the menu, even if the game has a dosbox.bat")
    sub = p.add_subparsers(dest="command", metavar="command", required=True)
    text = "put each game in a zip inside a zip, the only form that starts in the browser"
    c = sub.add_parser("pack", help=text, description=text[0].upper() + text[1:] + ".\n\n"
                       "Reads Game.pc folders and Game.zip files. The originals are only read, and\n"
                       "files that already exist in the output folder are never overwritten.",
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_argument("source", help="folder with the games")
    c.add_argument("output", help="folder for the packed games, outside the source folder")
    c.add_argument("--apply", action="store_true", help="really write the files (without this it is a preview)")
    c.add_argument("--limit", type=int, metavar="N", help="stop after N games, to test first")
    c.add_argument("--no-autostart", action="store_true",
                   help="always show the menu, even if the game has a dosbox.bat")
    return p


def folder_files(folder):
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.lower() not in IGNORE)
        for f in sorted(files):
            if f.lower() not in IGNORE and not f.startswith("._"):
                path = Path(root) / f
                yield path, path.relative_to(folder).as_posix()


def write(game, files, target, title, autostart, out):
    part = out / f".{title}.part"
    with tempfile.TemporaryDirectory(dir=out, prefix=".pack") as tmp:
        inner = game
        if files is not None:
            inner = Path(tmp) / "inner.zip"
            with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
                for path, name in files:
                    z.write(path, name)
                if autostart:
                    z.writestr("AUTOBOOT.DBP", "C:\\DOSBOX.BAT\r\n")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, strict_timestamps=False) as z:
            z.write(inner, f"{title}.zip")
    part.rename(target)


def pack(a):
    src, out = Path(a.source).expanduser().resolve(), Path(a.output).expanduser().resolve()
    if not src.is_dir():
        sys.exit(f"Error: folder not found: {src}")
    if out == src or src in out.parents:
        sys.exit("Error: the output folder must be outside the source folder")
    if a.apply:
        out.mkdir(parents=True, exist_ok=True)
    done = auto = skipped = 0
    for game in sorted(src.iterdir()):
        folder = game.is_dir() and game.suffix.lower() == ".pc"
        if not folder and not (game.is_file() and game.suffix.lower() == ".zip"):
            continue
        if a.limit is not None and done >= a.limit:
            break
        title = game.name[: -len(game.suffix)]
        target = out / f"{title}.zip"
        reason = ""
        try:
            files = list(folder_files(game)) if folder else None
            if folder:
                names = [n.lower() for _, n in files]
            else:
                with zipfile.ZipFile(game) as z:
                    names = [n.lower() for n in z.namelist() if not n.endswith("/")]
            if target.exists():
                reason = "already in the output folder"
            elif not folder and len(names) == 1 and names[0].endswith(".zip"):
                reason = "already packed"
            elif not any(n.endswith(PLAYABLE) for n in names):
                kinds = sorted({Path(n).suffix or "(none)" for n in names})[:6]
                reason = f"no DOS program inside, found {' '.join(kinds) or 'nothing'}"
            if not reason:
                start = folder and "dosbox.bat" in names and "autoboot.dbp" not in names and not a.no_autostart
                if a.apply:
                    write(game, files, target, title, start, out)
        except (zipfile.BadZipFile, OSError) as e:
            reason = f"cannot read or write it ({e})"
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


def main(argv=None):
    sys.exit(pack(parser().parse_args(argv)))
