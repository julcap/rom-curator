"""The command line shared by all systems. Everything is a preview until you add --apply."""
import argparse
import configparser
import csv
import difflib
import os
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

from . import core
from .systems import SYSTEMS, System

ROOT = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "collection": "/mnt/emulators/Collection",
    "romm": "/srv/nfs/romm/library/roms",
    "removed": "/srv/nfs/romm/removed",
    "owner": "1000:1000",
    "keep_free": "20",
    "prefer": "usa,world,europe,uk,australia,canada,unknown,japan",
}


def fail(message):
    sys.exit(f"Error: {message}")


def gb(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.1f} MB"


def settings(system: System):
    conf = configparser.ConfigParser(defaults=DEFAULTS, interpolation=None)
    conf.read(ROOT / "config.ini", encoding="utf-8")
    if not conf.has_section(system.name):
        conf.add_section(system.name)
    return conf[system.name]


class Help(argparse.ArgumentDefaultsHelpFormatter):
    """Show default values, but only where they say something."""

    def _get_help_string(self, action):
        if action.default in (None, False):
            return action.help
        return super()._get_help_string(action)


def parser(system: System, conf):
    script = f"{system.name}.py"
    p = argparse.ArgumentParser(
        prog=script, formatter_class=argparse.RawDescriptionHelpFormatter,
        description=f"Manage the {system.title} games in RomM.\n\n"
                    "copy, prune and undo only show what they would do, until you add --apply.\n"
                    "Nothing is ever deleted, and the NAS collection is only read.",
        epilog=f"examples:\n"
               f"  python3 {script} copy                     preview copying the top 100\n"
               f"  python3 {script} copy --apply             copy the top 100\n"
               f"  python3 {script} copy --top 400 --apply   copy the most popular 400\n"
               f"  python3 {script} prune --top 400          preview moving out all other games\n"
               f"  python3 {script} undo --apply             put the games that were moved out back\n"
               f"  python3 {script} list --top 100           show the top 100 and what you have\n\n"
               f"Each command has its own help: python3 {script} copy --help")
    sub = p.add_subparsers(dest="command", metavar="command", required=True)

    def command(name, text, *, src=False, top=None, apply=None):
        c = sub.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".",
                           formatter_class=Help)
        if apply:
            c.add_argument("--apply", action="store_true", help=apply)
        if top:
            c.add_argument("--top", type=int, default=top, metavar="N", help="how many games of the list to use")
        if src:
            c.add_argument("--src", metavar="DIR", default=conf.get("src"),
                           help="games folder in the collection (found by itself if not given)")
        c.add_argument("--dst", metavar="DIR", default=conf.get("dst"),
                       help="games folder in RomM (found by itself if not given)")
        return c

    c = command("copy", "copy games from the collection to RomM", src=True, top=100,
                apply="really copy (without this it is a preview)")
    c.add_argument("--prefer", metavar="REGIONS", default=conf["prefer"], help="region order, best first")
    c.add_argument("--extra", metavar="FILE", help="text file with more titles to copy, one per line")
    c.add_argument("--max-gb", type=float, metavar="GB", help="choose at most this much")
    c.add_argument("--keep-free", type=float, metavar="PERCENT", default=float(conf["keep_free"]),
                   help="part of the disk to leave free")
    c.add_argument("--owner", metavar="UID:GID", default=conf["owner"], help="owner of the copies when run as root")
    c.add_argument("--report", metavar="FILE", help="also write the full result to a CSV file")

    c = command("prune", "move games that are not on the list out of RomM", src=True, top=400,
                apply="really move (without this it is a preview)")
    c.add_argument("--keep", metavar="FILE", default=str(ROOT / "keep" / f"{system.name}.txt"),
                   help="text file with titles to keep anyway, one per line")
    c.add_argument("--not-on-nas", action="store_true",
                   help="also move games that the collection does not have")
    c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games are moved to")
    c.add_argument("--report", metavar="FILE", help="also write the full result to a CSV file")

    c = command("undo", "put the games that prune moved out back into RomM",
                apply="really move (without this it is a preview)")
    c.add_argument("--removed", metavar="DIR", default=conf["removed"], help="where the games were moved to")

    command("list", "show the ranked list and where each game is", src=True, top=100)
    return p


def find_src(system: System, given, conf):
    if given:
        path = Path(given)
        if not path.is_dir():
            fail(f"collection folder not found: {path}")
        return path.resolve()
    base = Path(conf["collection"])
    if not base.is_dir():
        fail(f"collection not found: {base}. Is the NAS mounted?")
    maker = base / system.maker
    look = maker if maker.is_dir() else base
    found = [d for d in sorted(look.iterdir()) if d.is_dir() and re.search(system.nas, d.name, re.I)]
    if len(found) != 1:
        names = ", ".join(d.name for d in found) or "none"
        fail(f"cannot tell which folder in {look} holds {system.title} (found: {names}). Give it with --src.")
    games = found[0] / "Games"
    return (games if games.is_dir() else found[0]).resolve()


def find_dst(system: System, given, conf):
    if given:
        return Path(given).resolve()
    base = Path(conf["romm"])
    if not base.is_dir():
        fail(f"RomM library not found: {base}")
    return next((base / n for n in system.romm if (base / n).is_dir()), base / system.romm[0]).resolve()


def load_list(system: System, top):
    if top < 1:
        fail("--top must be 1 or more")
    games = core.read_list(ROOT / "lists" / f"{system.name}.txt")
    if top > len(games):
        print(f"The {system.title} list has {len(games)} games, so all of them are used.")
    return games[:top]


def write_report(path, rows):
    if path and rows:
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        print(f"Report: {Path(path).resolve()}")


def apart(*folders):
    for i, a in enumerate(folders):
        for b in folders[i + 1:]:
            if a == b or a in b.parents or b in a.parents:
                fail(f"these folders must not contain each other: {a} and {b}")


def read_source(system, src):
    print(f"Collection: {src}")
    games = core.index(src, system.formats, system.discs)
    if not games:
        fail("no games found in the collection. Is the NAS mounted?")
    return games


def copy(system, a, conf):
    src, dst = find_src(system, a.src, conf), find_dst(system, a.dst, conf)
    apart(src, dst)
    games = read_source(system, src)
    print(f"RomM:       {dst}")
    have = core.index(dst, system.formats, system.discs)
    print(f"{len(games)} games in the collection, {len(have)} in RomM.\n")
    wanted = load_list(system, a.top) + (core.read_list(Path(a.extra)) if a.extra else [])
    prefer = [p.strip().lower() for p in a.prefer.split(",") if p.strip()]

    if not dst.parent.is_dir():
        fail(f"folder not found: {dst.parent}")
    disk = shutil.disk_usage(dst if dst.exists() else dst.parent)
    room = disk.free - disk.total * a.keep_free / 100
    if a.max_gb is not None:
        room = min(room, a.max_gb * 1e9)

    rows, todo, total, used, titles = [], [], 0, set(), list(games)
    for rank, names in enumerate(wanted, 1):
        keys = list(dict.fromkeys(core.key(n) for n in names))
        row = {"rank": rank, "game": names[0], "status": "", "region": "", "size": "", "note": ""}
        if any(k in have for k in keys):
            row["status"] = "in RomM"
        elif any(k in used for k in keys):
            continue
        else:
            found = [(k, core.choose(games[k], prefer, system.formats)) for k in keys if k in games]
            found = [(k, c) for k, c in found if c]
            if not found:
                row["status"] = "not found"
                near = difflib.get_close_matches(keys[0], titles, 2, 0.85)
                row["note"] = "similar: " + "; ".join(next(iter(games[n].values()))[0].name for n in near) if near else ""
            else:
                k, best = min(found, key=lambda f: (f[1].incomplete, core.region_rank(f[1].regions, prefer)))
                used.update(keys)
                row.update(region=" ".join(best.regions), size=gb(best.size),
                           note="a disc seems to be missing" if best.incomplete
                           else "" if best.english else "not an English version")
                if total + best.size > room:
                    row["status"] = "no room"
                else:
                    row["status"] = "to copy"
                    total += best.size
                    todo.append((row, best))
        rows.append(row)

    for r in rows:
        if r["status"] != "in RomM":
            extra = ", ".join(x for x in (r["region"], r["size"], r["note"]) if x)
            print(f"{r['rank']:>4}  {r['status']:<9}  {r['game']}" + (f"  [{extra}]" if extra else ""))
    print("\n" + ", ".join(f"{n} {s}" for s, n in Counter(r["status"] for r in rows).items()))
    print(f"To copy: {len(todo)} games, {gb(total)}. "
          f"Disk: {gb(disk.free)} free of {gb(disk.total)}, keeping {a.keep_free:g}% free.")

    failed = 0
    if a.apply:
        failed = copy_files(todo, dst, a.owner)
    else:
        print("\nPreview only, nothing was copied. Add --apply to copy.")
    write_report(a.report, rows)
    return 1 if failed else 0


def copy_files(todo, dst, owner):
    uid = gid = None
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        uid, gid = map(int, owner.split(":"))
    if not dst.exists():
        dst.mkdir()
        if uid is not None:
            os.chown(dst, uid, gid)
    failed = 0
    print()
    for n, (row, game) in enumerate(todo, 1):
        print(f"[{n}/{len(todo)}] {game.name} ({gb(game.size)})", flush=True)
        single = len(game.files) == 1
        final = dst / (game.files[0].name if single else game.name)
        part = dst / f".{final.name}.part"
        try:
            if final.exists():
                raise OSError("this name already exists in RomM")
            made = []
            if not single:
                part.mkdir(exist_ok=True)
                made.append(part)
            for f in game.files:
                target = part if single else part / f.name
                shutil.copyfile(f, target)
                if target.stat().st_size != f.stat().st_size:
                    raise OSError(f"{f.name} has another size after copying")
                made.append(target)
            for t in made:
                if uid is not None:
                    os.chown(t, uid, gid)
                os.chmod(t, 0o755 if t.is_dir() else 0o644)
            part.rename(final)
            row["status"] = "copied"
        except OSError as e:
            failed += 1
            row["status"], row["note"] = "failed", str(e)
            print(f"      failed: {e}")
    print(f"\n{len(todo) - failed} copied, {failed} failed.")
    return failed


def entries(system, folder):
    """The games in a RomM folder: each file or folder at the top level is one entry."""
    for p in sorted(folder.iterdir()):
        if p.name.startswith((".", "@", "#")):
            continue
        if p.is_dir():
            yield p, core.key(core.split_disc(p.name)[1] if system.discs else p.name)
        else:
            stem = p.stem
            ok = p.suffix.lower() in system.formats
            yield p, core.key(core.split_disc(stem)[1] if system.discs else stem) if ok else None


def size_of(p):
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size


def prune(system, a, conf):
    dst = find_dst(system, a.dst, conf)
    if not dst.is_dir():
        fail(f"RomM folder not found: {dst}")
    away = Path(a.removed).resolve() / dst.name
    apart(dst, away)
    wanted = load_list(system, a.top)
    keep_file = Path(a.keep)
    if keep_file.is_file():
        wanted += core.read_list(keep_file)
    elif a.keep != str(ROOT / "keep" / f"{system.name}.txt"):
        fail(f"file not found: {keep_file}")
    keep = {core.key(n) for names in wanted for n in names}
    on_nas = set()
    if not a.not_on_nas:
        src = find_src(system, a.src, conf)
        apart(src, dst)
        apart(src, away)
        on_nas = set(read_source(system, src))
    print(f"RomM:       {dst}\n")

    rows, go, total = [], [], 0
    for p, k in entries(system, dst):
        if k is None:
            status = "not a game"
        elif k in keep:
            status = "keep"
        elif not a.not_on_nas and k not in on_nas:
            status = "stays, not on NAS"
        else:
            status = "to move"
            total += size_of(p)
            go.append(p)
        rows.append({"file": p.name, "status": status})
    for r in rows:
        if r["status"] != "keep":
            print(f"{r['status']:<18} {r['file']}")
    print("\n" + (", ".join(f"{n} {s}" for s, n in Counter(r["status"] for r in rows).items()) or "RomM has no games here."))
    print(f"To move out: {len(go)}, {gb(total)}.")
    if a.apply and go:
        moved = move(go, away)
        print(f"{moved} moved to {away}\nThe space is only free after you delete that folder yourself.")
    elif go:
        print(f"\nPreview only, nothing was moved. Add --apply to move them to {away}")
        print(f"To keep a game, put its title in {keep_file}")
    write_report(a.report, rows)
    return 0


def move(paths, folder):
    folder.mkdir(parents=True, exist_ok=True)
    if paths and folder.stat().st_dev != paths[0].parent.stat().st_dev:
        fail(f"{folder} is on another disk. Choose a folder on the same disk with --removed.")
    moved = 0
    for p in paths:
        if (folder / p.name).exists():
            print(f"skipped, already there: {p.name}")
            continue
        p.rename(folder / p.name)
        moved += 1
    return moved


def undo(system, a, conf):
    dst = find_dst(system, a.dst, conf)
    away = Path(a.removed).resolve() / dst.name
    back = sorted(away.iterdir()) if away.is_dir() else []
    if not back:
        print(f"Nothing to put back in {away}")
        return 0
    for p in back:
        print(p.name)
    if a.apply:
        print(f"\n{move(back, dst)} put back in {dst}")
    else:
        print(f"\n{len(back)} would go back to {dst}. Add --apply to do it.")
    return 0


def show(system, a, conf):
    wanted = load_list(system, a.top)
    dst = find_dst(system, a.dst, conf)
    have = core.index(dst, system.formats, system.discs)
    games = read_source(system, find_src(system, a.src, conf))
    counts = Counter()
    print()
    for rank, names in enumerate(wanted, 1):
        keys = {core.key(n) for n in names}
        where = "in RomM" if keys & set(have) else "on NAS" if keys & set(games) else "missing"
        counts[where] += 1
        print(f"{rank:>4}  {where:<8}  {names[0]}")
    print("\n" + ", ".join(f"{n} {s}" for s, n in counts.items()))
    return 0


def main(name, argv=None):
    system = SYSTEMS[name]
    conf = settings(system)
    a = parser(system, conf).parse_args(argv)
    try:
        code = {"copy": copy, "prune": prune, "undo": undo, "list": show}[a.command](system, a, conf)
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run it again to continue; finished games are skipped.")
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    except OSError as e:
        fail(e)
    sys.exit(code)
