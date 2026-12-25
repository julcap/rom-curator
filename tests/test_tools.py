import contextlib
import importlib.util
import io
import json
import os
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from romtop import cli, collection, convert, core, dos, guide, tools, verify  # noqa: E402
from romtop import config as cfg  # noqa: E402
from romtop.systems import SYSTEMS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def run(func, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            func(*args)
            code = 0
        except SystemExit as e:
            code = e.code or 0
            if isinstance(code, str):
                out.write(code)
    return code, out.getvalue()


def romtop_script():
    """romtop.py has the same name as the romtop folder, and import finds the folder first."""
    spec = importlib.util.spec_from_file_location("romtop_script", ROOT / "romtop.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.src, self.dst, self.removed = self.root / "nas", self.root / "romm", self.root / "removed"
        self.src.mkdir()
        self.dst.mkdir()
        # Not the real folder: your own config.ini and favorites must not change the results, and logs stay out of it.
        repo = self.root / "repo"
        repo.mkdir()
        (repo / "lists").symlink_to(ROOT / "lists")
        self.patch(cli, "ROOT", repo)

    def patch(self, *args, **kwargs):
        p = mock.patch.object(*args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def put(self, base, name, data=None):
        p = base / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if data is not None else os.urandom(200))
        return p

    def tool(self, system, command, *extra):
        args = [command, "--dst", str(self.dst)]
        if command in ("missing", "duplicates", "organize", "check"):
            args = [command]
        if command == "duplicates":
            args += ["--to-delete", str(self.root / "to_delete")]
        if command != "undo":
            args += ["--src", str(self.src)]
        if command in ("prune", "undo"):
            args += ["--removed", str(self.removed)]
        if command == "copy":
            args += ["--keep-free", "0"]
        return run(cli.main, system, args + list(extra))

    def names(self, folder):
        return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


class Titles(unittest.TestCase):
    def test_same_game(self):
        for a, b in (("Legend of Zelda, The - A Link to the Past (USA)", "The Legend of Zelda: A Link to the Past"),
                     ("Final Fantasy VII", "Final Fantasy 7"), ("Pokémon Snap", "Pokemon Snap"),
                     ("Tony Hawk's Pro Skater 2", "Tony Hawks Pro Skater 2"), ("Q & A", "Q and A")):
            self.assertEqual(core.key(a), core.key(b))

    def test_other_game(self):
        for a, b in (("Mega Man X", "Mega Man X2"), ("Tekken", "Tekken 2"), ("Final Fantasy VI", "Final Fantasy VII")):
            self.assertNotEqual(core.key(a), core.key(b))

    def test_lists(self):
        for s in SYSTEMS:
            games = core.read_list(ROOT / "lists" / f"{s}.txt")
            self.assertGreaterEqual(len(games), 5, s)  # the SuperGrafx has only five games
            seen = {}
            for g in games:
                for k in {core.key(n) for n in g}:
                    self.assertFalse(k in seen, f"{s}: {g} and {seen.get(k)}")
                    seen[k] = g


    def test_favorites_are_on_the_lists(self):
        for s in SYSTEMS:
            file = ROOT / "favorites" / f"{s}.txt"
            known = {core.key(n) for g in core.read_list(ROOT / "lists" / f"{s}.txt") for n in g}
            for names in core.read_list(file) if file.is_file() else []:
                self.assertTrue(core.key(names[0]) in known, f"{s}: {names[0]}")


class Copy(Base):
    def test_preview_changes_nothing(self):
        self.put(self.src, "USA/Super Metroid (Japan, USA) (En,Ja).sfc")
        code, out = self.tool("snes", "copy")
        self.assertEqual(code, 0, out)
        self.assertIn("To copy: 1 games", out)
        self.assertEqual(self.names(self.dst), [])

    def test_best_version(self):
        self.put(self.src, "Europe/Super Mario World (Europe) (Rev 1).sfc")
        self.put(self.src, "USA/Super Mario World (USA).sfc")
        self.put(self.src, "USA/Super Mario World (USA) (Virtual Console).sfc")
        self.put(self.src, "USA/Super Mario World (USA) (Beta).sfc")
        self.put(self.src, "USA/F-Zero (USA) (Pirate).sfc")
        self.tool("snes", "copy", "--apply")
        self.assertEqual(self.names(self.dst), ["Super Mario World (USA).sfc"])

    def test_newest_revision(self):
        self.put(self.src, "USA/F-Zero (USA).sfc")
        self.put(self.src, "USA/F-Zero (USA) (Rev 1).sfc")
        self.tool("snes", "copy", "--apply")
        self.assertEqual(self.names(self.dst), ["F-Zero (USA) (Rev 1).sfc"])

    def test_region_order(self):
        self.put(self.src, "Europe/F-Zero (Europe).sfc")
        self.put(self.src, "USA/F-Zero (USA).sfc")
        self.tool("snes", "copy", "--apply", "--prefer", "europe,usa")
        self.assertEqual(self.names(self.dst), ["F-Zero (Europe).sfc"])

    def test_discs_stay_together(self):
        for d in (1, 2, 3):
            self.put(self.src, f"USA/Final Fantasy VII (USA) (Disc {d}).chd")
        self.tool("psx", "copy", "--apply")
        self.assertEqual(self.names(self.dst), [f"Final Fantasy VII (USA)/Final Fantasy VII (USA) (Disc {d}).chd"
                                                for d in (1, 2, 3)])

    def test_one_title(self):
        for n in ("Tekken 3 (USA).chd", "Hugo 2 (Europe).chd", "Gran Turismo 2 (USA).chd"):
            self.put(self.src, n)
        out = self.tool("psx", "copy", "--title", "tekken III", "--title", "Hugo 2", "--apply")[1]
        self.assertEqual(self.names(self.dst), ["Hugo 2 (Europe).chd", "Tekken 3 (USA).chd"])
        self.assertIn("prune would move it out again: Hugo 2.", out)
        self.assertIn("similar: Gran Turismo 2 (USA)", self.tool("psx", "copy", "--title", "Turismo")[1])
        self.assertIn("in dst      Tekken 3", self.tool("psx", "copy", "--title", "Tekken 3")[1])
        # another name from the list
        self.put(self.src, "Super Probotector - Alien Rebels (Europe).sfc")
        self.assertIn("1 to copy", self.tool("snes", "copy", "--title", "Contra III - The Alien Wars")[1])

    def test_incomplete_only_when_asked(self):
        self.put(self.src, "Metal Gear Solid (USA) (Disc 1).chd")
        out = self.tool("psx", "copy", "--apply")[1]
        self.assertEqual(self.names(self.dst), [])
        self.assertIn("incomplete  Metal Gear Solid", out)
        self.tool("psx", "copy", "--apply", "--incomplete")
        self.assertEqual(self.names(self.dst), ["Metal Gear Solid (USA) (Disc 1).chd"])

    def test_similar_names(self):
        self.put(self.src, "Castlevania - Symphony of the Nite (USA).chd")
        self.put(self.src, "Tekken 2 (USA).chd")
        self.put(self.src, "Magical Drop (Japan).chd")
        self.assertNotIn("similar: Magical Drop", self.tool("psx", "missing", "--top", "400")[1])
        for command in ("missing", "list", "copy"):
            lines = self.tool("psx", command)[1].splitlines()
            line = next(x for x in lines if "Castlevania - Symphony of the Night" in x)
            self.assertIn("similar: Castlevania - Symphony of the Nite", line)
            self.assertNotIn("similar", next(x for x in lines if x.split("  [")[0].endswith(" Tekken 3")))

    def test_search(self):
        for n in ("USA/Final Fantasy VII (USA) (Disc 1).chd", "USA/Final Fantasy VII (USA) (Disc 2).chd",
                  "Europe/Final Fantasy VII (Europe) (Disc 1).chd", "USA/Final Fantasy VIII (USA) (Disc 1).chd",
                  "USA/Tekken 3 (USA) (Beta).chd", "USA/Hugo 2 (Europe).chd"):
            self.put(self.src, n)
        self.put(self.dst, "Hugo 2 (Europe).chd")
        self.put(self.src, "USA/My Own Mix (USA).chd")
        out = self.tool("psx", "search", "final", "fantasy", "7")[1]
        self.assertIn("2 discs", out)
        self.assertIn("incomplete", out)
        self.assertNotIn("VIII", out)
        self.assertIn("beta, demo or hack", self.tool("psx", "search", "tekken")[1])
        out = self.tool("psx", "search", "hugo")[1]
        self.assertIn("in src  USA/Hugo 2", out)
        self.assertIn("in dst  Hugo 2", out)
        self.assertIn("not on the list", self.tool("psx", "search", "own mix")[1])
        self.assertIn("  missing", self.tool("psx", "search", "silent hill")[1])
        self.assertEqual(self.tool("psx", "search", "zzzz")[0], 1)
        self.put(self.src, "Contra III - The Alien Wars (USA).sfc")
        self.assertIn("in src", self.tool("snes", "search", "probotector")[1])

    def test_cue_and_gdi(self):
        self.put(self.src, "USA/Tekken 3 (USA).cue", b'FILE "Tekken 3 (USA).bin" BINARY\n')
        self.put(self.src, "USA/Tekken 3 (USA).bin")
        self.tool("psx", "copy", "--apply")
        self.assertEqual(self.names(self.dst), ["Tekken 3 (USA)/Tekken 3 (USA).bin", "Tekken 3 (USA)/Tekken 3 (USA).cue"])
        d = self.root / "dcnas"
        self.put(d, "USA/Shenmue (USA)/Shenmue (USA).gdi", b'2\n1 0 4 2352 "track01.bin" 0\n2 756 0 2352 track02.raw 0\n')
        self.put(d, "USA/Shenmue (USA)/track01.bin")
        self.put(d, "USA/Shenmue (USA)/track02.raw")
        self.src = d
        self.tool("dreamcast", "copy", "--apply")
        self.assertIn("Shenmue (USA)/track02.raw", self.names(self.dst))

    def test_broken_cue_uses_other_version(self):
        self.put(self.src, "USA/Tekken 3 (USA).cue", b'FILE "gone.bin" BINARY\n')
        self.put(self.src, "Europe/Tekken 3 (Europe).PBP")
        self.tool("psx", "copy", "--apply")
        self.assertEqual(self.names(self.dst), ["Tekken 3 (Europe).PBP"])

    def test_skips_other_name_already_there(self):
        self.put(self.dst, "Super Probotector - Alien Rebels (Europe).sfc")
        self.put(self.src, "USA/Contra III - The Alien Wars (USA).sfc")
        code, out = self.tool("snes", "copy", "--apply")
        self.assertIn("1 in dst", out)
        self.assertEqual(len(self.names(self.dst)), 1)

    def test_no_room_and_rerun(self):
        self.put(self.src, "USA/F-Zero (USA).sfc", b"x" * 3000)
        code, out = self.tool("snes", "copy", "--apply", "--max-gb", "0.000001")
        self.assertIn("1 no room", out)
        self.tool("snes", "copy", "--apply")
        code, out = self.tool("snes", "copy", "--apply")
        self.assertIn("0 copied, 0 failed", out)

    def test_extra(self):
        self.put(self.src, "USA/My Own Game (USA).sfc")
        extra = self.put(self.root, "extra.txt", b"My Own Game\n")
        self.tool("snes", "copy", "--apply", "--extra", str(extra))
        self.assertEqual(self.names(self.dst), ["My Own Game (USA).sfc"])

    def test_top(self):
        self.put(self.src, "USA/Ardy Lightfoot (USA).sfc")
        self.assertIn("To copy: 0", self.tool("snes", "copy")[1])
        self.assertIn("To copy: 1", self.tool("snes", "copy", "--top", "400")[1])
        self.assertNotEqual(self.tool("snes", "copy", "--top", "0")[0], 0)

    def test_empty_nas(self):
        code, out = self.tool("snes", "copy")
        self.assertNotEqual(code, 0)
        self.assertIn("mounted", out)

    def test_source_unchanged(self):
        self.put(self.src, "USA/F-Zero (USA).sfc")
        before = {p: (self.src / p).read_bytes() for p in self.names(self.src)}
        self.tool("snes", "copy", "--apply")
        self.assertEqual(before, {p: (self.src / p).read_bytes() for p in self.names(self.src)})


class Prune(Base):
    def setUp(self):
        super().setUp()
        for n in ("Super Metroid (USA).sfc", "Unknown Thing (USA).sfc", "Only Here (USA).sfc", "notes.txt"):
            self.put(self.dst, n)
        self.put(self.src, "USA/Unknown Thing (USA).7z")

    def test_preview(self):
        code, out = self.tool("snes", "prune")
        self.assertIn("To move out: 1", out)
        self.assertEqual(len(self.names(self.dst)), 4)

    def test_apply_and_undo(self):
        before = self.names(self.dst)
        self.tool("snes", "prune", "--apply")
        self.assertEqual(self.names(self.dst), ["Only Here (USA).sfc", "Super Metroid (USA).sfc", "notes.txt"])
        self.tool("snes", "undo")
        self.assertEqual(len(self.names(self.dst)), 3)
        self.tool("snes", "undo", "--apply")
        self.assertEqual(self.names(self.dst), before)

    def test_keep_file(self):
        keep = self.put(self.root, "keep.txt", b"Unknown Thing\n")
        self.assertIn("To move out: 0", self.tool("snes", "prune", "--keep", str(keep))[1])

    def test_not_in_src(self):
        self.assertIn("To move out: 2", self.tool("snes", "prune", "--not-in-src")[1])

    def test_folders_and_discs(self):
        self.put(self.dst, "Final Fantasy VII (USA)/a (Disc 1).chd")
        self.put(self.dst, "Final Fantasy VIII (USA) (Disc 1).7z")
        self.put(self.dst, "Boring (USA)/Boring (USA).cue")
        self.put(self.src, "USA/Boring (USA).chd")
        self.tool("psx", "prune", "--apply")
        left = self.names(self.dst)
        self.assertIn("Final Fantasy VII (USA)/a (Disc 1).chd", left)
        self.assertIn("Final Fantasy VIII (USA) (Disc 1).7z", left)
        self.assertNotIn("Boring (USA)/Boring (USA).cue", left)


class Collection(Base):
    def revert(self, system):
        log = next((cli.ROOT / "logs").iterdir())
        return run(cli.main, system, ["revert", str(log), "--apply"])

    def test_missing(self):
        self.put(self.src, "USA/Super Mario World (USA).sfc")
        self.put(self.src, "Japan/Super Metroid (Japan, USA) (En,Ja).sfc")
        self.put(self.src, "Europe/F-Zero (Europe).sfc")
        code, out = self.tool("snes", "missing", "--top", "100")
        self.assertIn("97 of the top 100 missing", out)
        code, out = self.tool("snes", "missing", "--region", "usa")
        self.assertIn("USA: 98 of the top 100 missing", out)
        self.assertIn("F-Zero  [you have: Europe]", out)
        self.assertNotEqual(self.tool("snes", "missing", "--region", "mars")[0], 0)

    def test_missing_files(self):
        self.put(self.src, "USA/Super Mario World (USA).sfc")
        for kind in ("txt", "json", "csv"):
            code, out = self.tool("snes", "missing", "--top", "100", "-o", str(self.root / f"m.{kind}"))
            self.assertEqual(code, 0, out)
        data = json.loads((self.root / "m.json").read_text())
        self.assertEqual((data["system"], data["count"], len(data["items"])), ("snes", 99, 99))
        self.assertEqual(len((self.root / "m.csv").read_text().splitlines()), 100)
        self.assertEqual(len(core.read_list(self.root / "m.txt")), 99)
        self.assertNotEqual(self.tool("snes", "missing", "-o", "m.pdf")[0], 0)
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.root)
        self.tool("snes", "missing", "-o", "json")
        self.assertTrue((self.root / "snes_missing.json").is_file())

    def test_list_filters(self):
        self.put(self.dst, "Tekken 3 (USA).chd")
        self.put(self.src, "Gran Turismo 2 (USA).chd")
        self.put(self.src, "Metal Gear Solid (USA) (Disc 1).chd")

        def shown(*args):
            out = self.tool("psx", "list", "--top", "400", *args)[1]
            self.assertIn("1 in dst", out)
            return [n for n in ("Tekken 3", "Gran Turismo 2", "Metal Gear Solid", "Silent Hill")
                    if any(x.endswith("  " + n) for x in out.splitlines())]
        self.assertEqual(shown("--missing"), ["Metal Gear Solid", "Silent Hill"])
        self.assertEqual(shown("--in-src"), ["Gran Turismo 2"])
        self.assertEqual(shown("--in-dst", "--in-src"), ["Tekken 3", "Gran Turismo 2"])
        self.assertEqual(len(shown()), 4)
        self.assertIn("incomplete  Metal Gear Solid", self.tool("psx", "list", "--top", "400")[1])

    def test_incomplete_game_is_missing(self):
        self.put(self.src, "USA/Final Fantasy VII (USA) (Disc 1).chd")
        self.put(self.src, "USA/Final Fantasy VII (USA) (Disc 3).chd")
        self.assertIn("Final Fantasy VII  [incomplete", self.tool("psx", "missing")[1])

    def test_exact_duplicates(self):
        self.put(self.src, "USA/Tekken 3 (USA).chd")
        self.put(self.src, "USA/Tekken 3 (USA).cue", b'FILE "Tekken 3 (USA) (Track 1).bin" BINARY\nFILE "Tekken 3 (USA) (Track 2).bin" BINARY\n')
        self.put(self.src, "USA/Tekken 3 (USA) (Track 1).bin")
        self.put(self.src, "USA/Tekken 3 (USA) (Track 2).bin")
        self.put(self.src, "Europe/Tekken 3 (Europe).chd")
        self.put(self.src, "USA/Tekken 3 (USA) (Rev 1).chd")
        self.put(self.src, "USA/Tekken 3 (USA) (Demo).chd")
        before = self.names(self.src)
        code, out = self.tool("psx", "duplicates")
        self.assertIn("1 games with extra copies", out)
        self.assertEqual(self.names(self.src), before)
        code, out = self.tool("psx", "duplicates", "--apply")
        self.assertEqual(self.names(self.src), ["Europe/Tekken 3 (Europe).chd", "USA/Tekken 3 (USA) (Demo).chd",
                                                "USA/Tekken 3 (USA) (Rev 1).chd", "USA/Tekken 3 (USA).chd"])
        self.assertEqual(len(self.names(self.root / "to_delete")), 3)
        self.assertEqual(self.revert("psx")[0], 0)
        self.assertEqual(self.names(self.src), before)

    def test_variants_are_no_duplicates(self):
        for n in ("F-Zero (Japan) (En).sfc", "F-Zero (Japan) (Ja).sfc", "F-Zero (Japan) (NP).sfc", "F-Zero (USA).sfc",
                  "F-Zero (USA, Europe).sfc"):
            self.put(self.src, n)
        self.put(self.src, "Zero 2 (Japan).sfc")
        self.put(self.src, "Zero 2' (Japan).sfc")
        code, out = self.tool("snes", "duplicates", "--apply")
        self.assertIn("0 games with extra copies", out)
        self.assertIn("1 to look at yourself", out)
        self.assertEqual(len(self.names(self.src)), 7)

    def test_loose_duplicates(self):
        self.put(self.src, "USA/F-Zero (USA).sfc")
        self.put(self.src, "USA/F-Zero (USA) (Rev 1).sfc")
        self.put(self.src, "Japan/F-Zero (Japan).sfc")
        self.assertIn("0 games", self.tool("snes", "duplicates")[1])
        self.tool("snes", "duplicates", "--match", "loose", "--apply")
        self.assertEqual(self.names(self.src), ["Japan/F-Zero (Japan).sfc", "USA/F-Zero (USA) (Rev 1).sfc"])

    def test_same_content(self):
        self.put(self.src, "USA/F-Zero (USA).sfc", b"a" * 50)
        self.put(self.src, "USA/F-Zero (USA) (Rev 1).sfc", b"a" * 50)
        self.put(self.src, "USA/Pilotwings (USA).sfc", b"b" * 50)
        self.put(self.src, "USA/SimCity (USA).sfc", b"b" * 50)
        code, out = self.tool("snes", "duplicates", "--match", "content", "--apply")
        self.assertIn("1 to look at yourself", out)
        self.assertEqual(len(self.names(self.src)), 3)

    def test_unsure_duplicates_stay(self):
        self.put(self.src, "USA/Final Fantasy VII (USA).PBP")
        for d in (1, 2, 3):
            self.put(self.src, f"USA/Final Fantasy VII (USA) (Disc {d}).chd")
        self.put(self.src, "USA/Tekken 3 (USA).chd")
        self.put(self.src, "USA/Tekken 3 (USA).cue", b'FILE "gone.bin" BINARY\n')
        code, out = self.tool("psx", "duplicates", "--apply")
        self.assertIn("2 to look at yourself", out)
        self.assertEqual(len(self.names(self.src)), 6)

    def test_organize(self):
        self.put(self.src, "Tekken 3 (USA).chd")
        self.put(self.src, "Europe/Doom (USA, Europe).chd")
        self.put(self.src, "Europe/WipeOut 2097 (E).PBP")
        self.put(self.src, "Japan/No Region.chd")
        self.put(self.src, "Mystery.chd")
        self.put(self.src, "Quake II (Europe)/Quake II (Europe).cue", b'FILE "Quake II (Europe).bin" BINARY\n')
        self.put(self.src, "Quake II (Europe)/Quake II (Europe).bin")
        self.put(self.src, "Broken (Japan).cue", b'FILE "gone.bin" BINARY\n')
        self.put(self.src, "Broken (Japan).bin")
        self.put(self.src, "D (USA).chd", b"new")
        self.put(self.src, "USA/D (USA).chd", b"old")
        before = self.names(self.src)
        self.tool("psx", "organize")
        self.assertEqual(self.names(self.src), before)
        code, out = self.tool("psx", "organize", "--apply")
        self.assertIn("5 files moved, 1 skipped", out)
        self.assertEqual(self.names(self.src), sorted([
            "USA/Tekken 3 (USA).chd", "USA/Doom (USA, Europe).chd", "Europe/WipeOut 2097 (E).PBP",
            "Japan/No Region.chd", "Unknown/Mystery.chd", "Europe/Quake II (Europe)/Quake II (Europe).cue",
            "Europe/Quake II (Europe)/Quake II (Europe).bin", "Broken (Japan).cue", "Broken (Japan).bin",
            "D (USA).chd", "USA/D (USA).chd"]))
        self.assertEqual((self.src / "USA/D (USA).chd").read_bytes(), b"old")
        self.revert("psx")
        self.assertEqual(self.names(self.src), before)

    def test_check(self):
        self.put(self.src, "USA/Tekken 3 (USA).cue", b'FILE "gone.bin" BINARY\n')
        self.put(self.src, "USA/Final Fantasy VII (USA) (Disc 2).chd")
        self.put(self.src, "USA/Doom (USA).chd", b"")
        self.put(self.src, "USA/Quake II (Europe).chd")
        self.put(self.src, "USA/Loose (USA) (Track 2).bin")
        out = self.tool("psx", "check")[1]
        for text in ("missing track: USA/Tekken 3", "missing disc: USA/Final", "empty file: USA/Doom",
                     "wrong region folder: USA/Quake", "track without a cue or gdi file: USA/Loose"):
            self.assertIn(text, out)

    def test_one_region_folder(self):
        self.put(self.src, "Europe/Terranigma (Europe).sfc")
        self.src = self.src / "Europe"
        code, out = self.tool("snes", "organize", "--apply")
        self.assertTrue(code)
        self.assertIn("is a region folder", out)
        self.assertEqual(self.names(self.src), ["Terranigma (Europe).sfc"])
        self.assertIn("No problems found", self.tool("snes", "check")[1])

    def test_read_only_collection(self):
        self.put(self.src, "Tekken 3 (USA).chd")
        with mock.patch("os.access", return_value=False):
            code, out = self.tool("psx", "organize", "--apply")
        self.assertIn("writable", out)
        self.assertEqual(self.names(self.src), ["Tekken 3 (USA).chd"])


class Nintendo(Base):
    """Names with an ID, updates and DLC, and split images."""
    ACNH = "Animal Crossing New Horizons"

    def test_switch_copies_the_game_only(self):
        d = f"{self.ACNH} [NSP + update + DLC]/{self.ACNH} "
        self.put(self.src, d + "[World] [En,Ja,Fr] [01006F8002326000].nsp")
        self.put(self.src, d + "[World] [01006F8002326800][v131072].nsp", b"x" * 900)
        self.put(self.src, d + "[Happy Home Paradise] [01006F8002327001].nsp")
        self.put(self.src, "Celeste [NSP]/Celeste (Update).nsp")
        self.put(self.src, "Celeste [NSP]/Celeste [DLC].nsp")
        self.put(self.src, "Hades/Hades [Base + Update].nsp")
        self.tool("switch", "copy", "--apply")
        self.assertEqual(self.names(self.dst), [self.ACNH + " [World] [En,Ja,Fr] [01006F8002326000].nsp",
                                                "Hades [Base + Update].nsp"])
        self.assertIn("Celeste", self.tool("switch", "missing")[1])
        self.assertNotIn("Animal Crossing", self.tool("switch", "missing")[1])
        self.assertIn("To move out: 0", self.tool("switch", "prune")[1])

    def test_switch_name_from_folder(self):
        self.put(self.src, "Super_Mario_Odyssey [NSP + update]/abc-smo.nsp", b"x" * 500)
        self.put(self.src, "Super_Mario_Odyssey [NSP + update]/abc-smou.nsp", b"x" * 50)
        out = self.tool("switch", "duplicates", "--apply")[1]
        self.assertIn("do not say what they are", out)
        self.assertEqual(len(self.names(self.src)), 2)
        self.tool("switch", "copy", "--apply")
        self.assertEqual(self.names(self.dst), ["Super Mario Odyssey.nsp"])
        self.assertEqual((self.dst / "Super Mario Odyssey.nsp").stat().st_size, 500)

    def test_switch_duplicates(self):
        self.put(self.src, "a/Hades [World] [0100535012974000][v0].nsp")
        self.put(self.src, "b/Hades [World] [0100535012974000].xci")
        self.put(self.src, "a/Hades [World] [0100535012974800][v65536].nsp")
        self.put(self.src, "a/Work From Home [World] [01004330248F6000].nsp")
        self.put(self.src, "b/Work from Home [World] [0100120018F4C000].nsp")
        self.assertIn("another ID", self.tool("switch", "duplicates", "--apply")[1])
        for n in ("a/Work From Home [World] [01004330248F6000].nsp", "b/Work from Home [World] [0100120018F4C000].nsp"):
            (self.src / n).unlink()
        self.assertEqual(self.names(self.src), ["a/Hades [World] [0100535012974000][v0].nsp",
                                                "a/Hades [World] [0100535012974800][v65536].nsp"])

    def test_switch_updates_stay_with_the_game(self):
        for n in ("Hades [NSP]/Hades [World] [0100535012974000].nsp", "Hades [NSP]/Hades [0100535012974800].nsp",
                  "Hades [NSP]/DLC/Hades [0100535012975001].nsp", "Celeste [NSP]/Celeste [01002B30028F6000].nsp",
                  "Celeste [NSP]/Celeste [01002B30028F6800].nsp", "Loose [01002B30028F6800].nsp"):
            self.put(self.src, n)
        self.tool("switch", "organize", "--apply")
        self.assertEqual(self.names(self.src), sorted((
            "World/Hades [NSP]/Hades [World] [0100535012974000].nsp", "World/Hades [NSP]/Hades [0100535012974800].nsp",
            "World/Hades [NSP]/DLC/Hades [0100535012975001].nsp", "Unknown/Celeste [NSP]/Celeste [01002B30028F6000].nsp",
            "Unknown/Celeste [NSP]/Celeste [01002B30028F6800].nsp", "Loose [01002B30028F6800].nsp")))
        self.assertIn("0 files to move", self.tool("switch", "organize")[1])

    def test_wiiu(self):
        self.put(self.src, "USA/Project Zero - Maiden of Black Water (Europe) (En,Fr,De).wux")
        self.put(self.src, "USA/Splatoon (USA) [0005000010176900].wua")
        self.put(self.src, "USA/Splatoon (USA) [0005000E10176900].wua")
        self.tool("wiiu", "copy", "--apply")
        self.assertEqual(self.names(self.dst), ["Project Zero - Maiden of Black Water (Europe) (En,Fr,De).wux",
                                                "Splatoon (USA) [0005000010176900].wua"])
        self.assertIn("1 to Europe", self.tool("wiiu", "organize")[1])

    def test_wii_ids_and_split_images(self):
        for n in ("Mario Kart Wii [RMCE01]/RMCE01.wbfs", "Mario Kart Wii [RMCE01]/RMCE01.wbf1",
                  "RMGP01_Super Mario Galaxy/RMGP01.wbfs", "Punch-Out!! (USA).nkit.iso"):
            self.put(self.src, n)
        self.tool("wii", "copy", "--apply")
        self.assertEqual(self.names(self.dst), [
            "Mario Kart Wii [RMCE01] (USA)/RMCE01.wbf1", "Mario Kart Wii [RMCE01] (USA)/RMCE01.wbfs",
            "Punch-Out!! (USA).nkit.iso", "Super Mario Galaxy [RMGP01] (Europe).wbfs"])
        self.assertIn("3 in dst", self.tool("wii", "copy")[1])
        self.tool("wii", "organize", "--apply")
        self.assertEqual(self.names(self.src), [
            "Europe/RMGP01_Super Mario Galaxy/RMGP01.wbfs", "USA/Mario Kart Wii [RMCE01]/RMCE01.wbf1",
            "USA/Mario Kart Wii [RMCE01]/RMCE01.wbfs", "USA/Punch-Out!! (USA).nkit.iso"])


class Folders(Base):
    def test_found_by_name(self):
        conf = cli.settings(SYSTEMS["psp"])
        for n in ("PlayStation", "PlayStation 2", "PlayStation Portable/Games"):
            (self.root / "Collection/Sony" / n).mkdir(parents=True)
        for n in ("Nintendo Entertainment System", "Super Nintendo Entertainment System", "Nintendo 64", "GameCube",
                  "Wii", "Wii U", "Nintendo Switch", "Nintendo Switch 2"):
            (self.root / "Collection/Nintendo" / n).mkdir(parents=True)
        for n in ("Mega Drive", "Master System", "Game Gear", "Sega Saturn", "Dreamcast", "Mega-CD"):
            (self.root / "Collection/Sega" / n).mkdir(parents=True)
        want = {"psp": "Games", "psx": "PlayStation", "ps2": "PlayStation 2", "nes": "Nintendo Entertainment System",
                "snes": "Super Nintendo Entertainment System", "n64": "Nintendo 64", "gamecube": "GameCube",
                "wii": "Wii", "wiiu": "Wii U", "switch": "Nintendo Switch",
                "megadrive": "Mega Drive", "mastersystem": "Master System", "gamegear": "Game Gear",
                "saturn": "Sega Saturn", "dreamcast": "Dreamcast"}
        conf["collection"] = str(self.root / "Collection")
        for s, folder in want.items():
            self.assertEqual(cli.find_src(SYSTEMS[s], None, conf).name, folder)

    def ini(self, text):
        (self.root / "config.ini").write_text(
            f"[DEFAULT]\ncollection = {self.root / 'Collection'}\nrom_destination = {self.dst}\n" + text)
        with mock.patch.object(cli, "ROOT", self.root):
            return {s: cli.settings(SYSTEMS[s]) for s in ("snes", "gamecube")}

    def test_folder_names(self):
        maker = self.root / "Collection/Nintendo"
        snes, gc = SYSTEMS["snes"], SYSTEMS["gamecube"]
        for n in ("super-nintendo", "Nintendo - GameCube", "My Games", "SNES"):
            (maker / n).mkdir(parents=True)
        conf = self.ini("")
        self.assertEqual(cli.find_src(snes, None, conf["snes"]).name, "super-nintendo")  # before SNES in the list
        self.assertEqual(cli.find_src(gc, None, conf["gamecube"]).name, "Nintendo - GameCube")
        self.assertEqual(cli.find_dst(snes, None, conf["snes"]), self.dst / "snes")
        conf = self.ini("[collection folders]\nsnes = mygames\n[destination folders]\nsnes = best, sfam\n")
        self.assertEqual(cli.find_src(snes, None, conf["snes"]).name, "My Games")
        self.assertEqual(cli.find_dst(snes, None, conf["snes"]), self.dst / "best")
        (self.dst / "sfam").mkdir()
        self.assertEqual(cli.find_dst(snes, None, conf["snes"]), self.dst / "sfam")
        self.assertEqual(cli.find_src(gc, None, conf["gamecube"]).name, "Nintendo - GameCube")  # not changed

    def test_layout(self):
        snes, maker = SYSTEMS["snes"], self.root / "Collection/Nintendo/SNES"
        self.put(maker, "Roms/Chrono Trigger (USA).sfc")
        self.put(maker, "Games/Europe/EarthBound (USA).sfc")
        for text, folder, by_region in (("Games/{region}", "Games", True), ("Roms", "Roms", False),
                                        ("{region}", "SNES", True), (".", "SNES", False), ("Nope", "SNES", False)):
            conf = self.ini(f"[snes]\nlayout = {text}\n")["snes"]
            self.assertEqual(cli.layout(conf)[1], by_region)
            self.assertEqual(cli.find_src(snes, None, conf).name, folder)
        for wrong in ("{region}/Games", "../x", "Games/{regio}"):
            self.assertIn("cannot read layout", run(cli.layout, self.ini(f"[snes]\nlayout = {wrong}\n")["snes"])[1])

        def tool(command):
            with mock.patch.object(cli, "ROOT", self.root):
                return run(cli.main, "snes", [command])[1]
        self.ini("[snes]\nlayout = Games/{region}\n")
        self.assertIn("Games/Europe/EarthBound (USA).sfc -> Games/USA/EarthBound (USA).sfc", tool("organize"))
        self.assertIn("wrong region folder", tool("check"))
        self.ini("[snes]\nlayout = Games\n")
        self.assertIn("no region folders", tool("organize"))
        self.assertIn("No problems found", tool("check"))

    def nas(self, *args):
        with mock.patch.object(cli, "ROOT", self.root):
            return run(cli.main, "snes", [*args])

    def test_split_a_mixed_system_folder(self):
        home = self.root / "Collection/Nintendo/SNES"
        for n in ("Chrono Trigger (USA).sfc", "Terranigma (Europe).sfc", "Mystery.sfc", "Japan/Bahamut Lagoon.sfc",
                  "EarthBound (USA)/EarthBound (USA).sfc", "Games/Europe/F-Zero (USA).sfc",
                  "Emulators/Snes9x (USA).zip", "BIOS/cx4.bin.zip"):
            self.put(home, n)
        self.ini("")
        before = self.names(home)
        out = self.nas("organize")[1]
        self.assertIn("Left alone, because these folders do not look like games: BIOS, Emulators", out)
        self.assertEqual(self.names(home), before)
        self.nas("organize", "--apply")
        self.assertEqual(self.names(home), [
            "BIOS/cx4.bin.zip", "Emulators/Snes9x (USA).zip", "Games/Europe/Terranigma (Europe).sfc",
            "Games/Japan/Bahamut Lagoon.sfc", "Games/USA/Chrono Trigger (USA).sfc",
            "Games/USA/EarthBound (USA)/EarthBound (USA).sfc", "Games/USA/F-Zero (USA).sfc", "Games/Unknown/Mystery.sfc"])
        self.assertIn("0 files to move", self.nas("organize")[1])
        self.nas("revert", str(next((self.root / "logs").iterdir())), "--apply")
        self.assertEqual(self.names(home), before)

    def test_split_any_folder(self):
        self.put(self.src, "Chrono Trigger (USA).sfc")
        self.ini("")
        self.assertIn("-> USA/Chrono", self.nas("organize", "--src", str(self.src))[1])
        self.nas("organize", "--src", str(self.src), "--layout", "Games/{region}", "--apply")
        self.assertEqual(self.names(self.src), ["Games/USA/Chrono Trigger (USA).sfc"])

    def test_zip(self):
        home, away = self.root / "Collection/Nintendo/SNES", self.root / "away"
        data = b"rom" * 5000
        self.put(home, "Games/USA/Chrono Trigger (USA).sfc", data)
        self.put(home, "Games/USA/F-Zero (USA).sfc")
        self.put(home, "Games/USA/F-Zero (USA).zip")
        self.put(home, "Emulators/tool.sfc")
        self.ini(f"to_delete = {away}\n")
        before = self.names(home)
        out = self.nas("zip")[1]
        self.assertIn("1 games are zipped already, 1 to zip", out)
        self.assertEqual(self.names(home), before)
        self.nas("zip", "--apply")
        with zipfile.ZipFile(home / "Games/USA/Chrono Trigger (USA).zip") as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, {"Chrono Trigger (USA).sfc": data})
        self.assertEqual(self.names(away), ["Nintendo/SNES/Games/USA/Chrono Trigger (USA).sfc"])
        self.assertEqual(self.names(home), ["Emulators/tool.sfc", "Games/USA/Chrono Trigger (USA).zip",
                                            "Games/USA/F-Zero (USA).sfc", "Games/USA/F-Zero (USA).zip"])
        self.nas("revert", str(next((self.root / "logs").iterdir())), "--apply")
        self.assertEqual(self.names(home), before)

    def test_zip_failure_keeps_the_original(self):
        game = self.put(self.src, "Chrono Trigger (USA).sfc", b"rom")
        self.ini(f"to_delete = {self.root / 'away'}\n")
        with mock.patch("zipfile.ZipFile.open", side_effect=lambda *a, **k: io.BytesIO(b"bad")):
            self.assertEqual(self.nas("zip", "--src", str(self.src), "--apply")[0], 1)
        self.assertEqual(game.read_bytes(), b"rom")
        self.assertEqual(self.names(self.src), [game.name])

    def test_zip_leaves_disc_systems_alone(self):
        self.put(self.src, "Tekken 3 (USA).chd")
        self.assertIn("unpack the whole game each time", run(cli.main, "psx", ["zip", "--src", str(self.src), "--apply"])[1])
        self.assertEqual(self.names(self.src), ["Tekken 3 (USA).chd"])

    def test_folder_name_mistakes(self):
        (self.root / "Collection/Nintendo/Other").mkdir(parents=True)
        conf = self.ini("")["snes"]
        self.assertIn("Super Nintendo", run(cli.find_src, SYSTEMS["snes"], None, conf)[1])
        self.assertIn("unknown system", run(self.ini, "[destination folders]\nsness = x\n")[1])
        for wrong, says in (("", "needs one or more"), ("SNES, Nintendo/SNES", "has a path: Nintendo/SNES")):
            conf = self.ini(f"[collection folders]\nsnes = {wrong}\n")["snes"]
            self.assertIn(says, run(cli.find_src, SYSTEMS["snes"], None, conf)[1])
        conf = self.ini("[collection folders]\nsnes = ./Other/\n")["snes"]
        self.assertEqual(cli.find_src(SYSTEMS["snes"], None, conf).name, "Other")

    def test_every_system_has_folder_names(self):
        for s in SYSTEMS.values():
            conf = cli.settings(s)
            for section in (cli.IN_COLLECTION, cli.IN_DESTINATION):
                self.assertTrue(cli.folder_names(s, conf, section))

    def test_relative_and_full_paths(self):
        games, romm = self.root / "Collection/Nintendo/SNES Best", self.root / "library"
        self.put(games, "Chrono Trigger (USA).sfc")
        self.put(self.src, "EarthBound (USA).sfc")
        romm.mkdir()
        ini = self.root / "config.ini"

        def copy(*args):
            with mock.patch.object(cli, "ROOT", self.root):
                return run(cli.main, "snes", ["copy", "--apply", "--keep-free", "0", *args])

        shutil.copytree(ROOT / "lists", self.root / "lists")
        ini.write_text(f"[DEFAULT]\ncollection = {self.root / 'Collection'}\nrom_destination = {romm}\n")
        copy("--src", "Nintendo/SNES Best", "--dst", "mine")
        self.assertEqual(self.names(romm), ["mine/Chrono Trigger (USA).sfc"])
        # the same in a system section of config.ini
        with open(ini, "a") as fh:
            fh.write("[snes]\nsrc = Nintendo/SNES Best\ndst = other\n")
        copy()
        self.assertEqual(self.names(romm / "other"), ["Chrono Trigger (USA).sfc"])
        # one of each
        copy("--src", str(self.src), "--dst", "mixed")
        self.assertEqual(self.names(romm / "mixed"), ["EarthBound (USA).sfc"])
        # full paths do not need the folders in config.ini
        ini.write_text("[DEFAULT]\ncollection = /does/not/exist\nrom_destination = /does/not/exist\n")
        copy("--src", str(self.src), "--dst", str(self.dst))
        self.assertEqual(self.names(self.dst), ["EarthBound (USA).sfc"])
        code, out = copy("--src", "Nintendo", "--dst", str(self.dst))
        self.assertIn("/does/not/exist/Nintendo", out)
        self.assertTrue(code)

    def test_romm_folder(self):
        conf = cli.settings(SYSTEMS["megadrive"])
        conf["rom_destination"] = str(self.dst)
        self.assertEqual(cli.find_dst(SYSTEMS["megadrive"], None, conf).name, "genesis")
        (self.dst / "megadrive").mkdir()
        self.assertEqual(cli.find_dst(SYSTEMS["megadrive"], None, conf).name, "megadrive")


class Arcade(Base):
    def test_codes(self):
        for n in ("mslug.zip", "kof98.zip", "zzz.zip", "## HACKS ##/mslug.zip", "hi/mslug.hi"):
            self.put(self.src, n)
        out = self.tool("neogeo", "copy", "--apply")[1]
        self.assertEqual(self.names(self.dst), ["kof98.zip", "mslug.zip"])
        self.assertIn("Metal Slug", out)
        self.assertNotIn("similar", out)
        self.assertIn("in dst      Metal Slug", self.tool("neogeo", "list")[1])
        self.assertIn("in src  mslug.zip", self.tool("neogeo", "search", "metal", "slug")[1])
        self.assertNotIn("Metal Slug - Super Vehicle-001\n", self.tool("neogeo", "missing")[1])
        self.assertIn("To move out: 0", self.tool("neogeo", "prune")[1])
        self.assertTrue(run(cli.main, "neogeo", ["organize"])[0])

    def test_atari_folder_names(self):
        base = self.root / "Collection"
        for n in ("Atari/Atari Lynx (LNX)", "Atari/Atari Lynx (LYX)", "Atari/Atari 7800 (A78)", "Atari/Atari 7800 (BIN)",
                  "Nintendo/Game Boy", "Nintendo/Game Boy Color", "Sega/Mega CD & Sega CD", "Arcade/MAME 2003-Plus"):
            (base / n).mkdir(parents=True)
        for system, name in (("lynx", "Atari Lynx (LYX)"), ("atari7800", "Atari 7800 (BIN)"), ("gb", "Game Boy"),
                             ("gbc", "Game Boy Color"), ("segacd", "Mega CD & Sega CD"), ("arcade", "MAME 2003-Plus")):
            conf = cli.settings(SYSTEMS[system])
            conf["collection"] = str(base)
            self.assertEqual(cli.find_src(SYSTEMS[system], None, conf).name, name)


class AllSystems(Base):
    def setUp(self):
        super().setUp()
        self.collection, self.romm = self.root / "Collection", self.root / "library"
        self.put(self.collection, "Nintendo/NES/Metroid (USA).nes")
        self.put(self.collection, "Nintendo/SNES/Chrono Trigger (USA).sfc")
        self.put(self.collection, "Nintendo/Wii/Punch-Out!! (USA).rvz")
        self.romm.mkdir()
        shutil.copytree(ROOT / "lists", self.root / "lists")
        (self.root / "config.ini").write_text(
            f"[DEFAULT]\ncollection = {self.collection}\nrom_destination = {self.romm}\nkeep_free = 0\n")
        patch = mock.patch.object(cli, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def all(self, *args):
        all_systems = romtop_script()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = all_systems.run(list(args))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue() + (code if isinstance(code, str) else "")


class All(AllSystems):
    def test_only_these_systems(self):
        for args in (("--system", "snes,nes", "copy", "--apply"), ("copy", "--system=snes,nes", "--apply")):
            code, out = self.all(*args)
            self.assertEqual(code, 0, out)
            self.assertLess(out.index("Super Nintendo"), out.index("Nintendo Entertainment System ==="))
            self.assertIn("2 of 2 systems done", out)
            self.assertEqual(self.names(self.romm), ["nes/Metroid (USA).nes", "snes/Chrono Trigger (USA).sfc"])

    def test_skip(self):
        out = self.all("--skip", "nes,snes", "copy")[1]
        self.assertNotIn("Super Nintendo", out)
        self.assertNotIn("Punch-Out", out)
        self.assertRegex(out, "Left out, because RomM cannot play them in the browser: gamecube, wii, wiiu, switch, ps2, dreamcast")
        out = self.all("--system", "nes,wii", "--skip", "wii", "list")[1]
        self.assertIn("in src      Metroid", out)
        self.assertNotIn("===", out)  # one system needs no headings

    def test_target(self):
        self.assertIn("Punch-Out", self.all("copy", "--target", "all")[1])
        self.assertNotIn("Left out", self.all("copy", "--target=all")[1])
        out = self.all("--system", "wii,nes", "copy")[1]  # chosen by name, so it is copied
        self.assertIn("Punch-Out", out)
        self.assertIn("RomM cannot play Nintendo Wii games in the browser", out)
        self.assertNotIn("Left out", out)
        self.assertIn("Nintendo Wii ===", self.all("list")[1])  # only copy looks at the target
        self.assertEqual(self.all("--system", "wii", "config", "set", "--target", "ALL")[0], 0)
        out = self.all("copy")[1]
        self.assertIn("Punch-Out", out)
        self.assertIn("browser: gamecube, wiiu, switch, ps2, dreamcast", out)
        self.assertIn("romm or all", self.all("config", "set", "--target", "retroarch")[1])
        self.assertEqual(self.names(self.romm), [])

    def test_other_targets(self):
        self.assertIn("one system at a time", self.all("copy", "--target", "retroarch")[1])
        self.assertIn("needs --dst", self.all("--system", "snes", "copy", "--target", "retroarch")[1])
        # the help and the choices only have what works for the system
        self.assertIn("(choose from", self.all("--system", "switch", "copy", "--target", "retroarch")[1])
        self.assertIn("(choose from", self.all("--system", "snes", "copy", "--target", "dosbox")[1])
        out = self.root / "retro"
        self.assertEqual(self.all("--system", "snes", "copy", "--target", "retroarch", "--dst", str(out), "--apply")[0], 0)
        self.assertEqual(self.names(out), ["Chrono Trigger (USA).sfc"])
        self.assertEqual(self.all("copy", "--target", "psp")[0], 2)

    def test_config_without_action_shows_the_settings(self):
        for who in ((), ("--system", "snes"), ("--system", "nes,snes")):
            code, out = self.all(*who, "config")
            self.assertEqual((code, out), self.all(*who, "config", "view"))
            self.assertIn("prefer", out)
        self.assertEqual(self.all("config", "--prefer", "japan")[0], 2)  # changing needs set

    def test_wrong_target_in_config(self):
        with open(self.root / "config.ini", "a") as fh:
            fh.write("target = ps2\n")
        for args in (("copy",), ("--system", "snes", "copy")):
            self.assertIn("It can be romm or all", self.all(*args)[1])

    def test_wrong_names_run_nothing(self):
        code, out = self.all("--system", "snes,ness", "copy", "--apply")
        self.assertIn("unknown system: ness. Did you mean nes?", out)
        self.assertIn("no systems left", self.all("--system", "nes", "--skip", "nes", "copy")[1])
        self.assertIn("needs one or more names", self.all("--system", "--top", "5", "copy")[1])
        self.assertEqual(self.names(self.romm), [])

    def test_options_of_one_system(self):
        other = self.put(self.root / "other", "EarthBound (USA).sfc").parent
        for args in (("copy", "--src", str(other), "--apply"), ("copy", f"--sr={other}", "--apply"),
                     ("missing", "-o", "x.txt"), ("favorites", "add", "Metroid"), ("config", "set", "--dst", "x")):
            code, out = self.all("--system", "nes,snes", *args)
            self.assertTrue(code, args)
            self.assertRegex(out, "for one system|for each system")
        self.assertEqual(self.names(self.romm), [])
        self.assertEqual(self.all("--system", "snes", "copy", "--src", str(other), "--apply")[0], 0)
        self.assertEqual(self.names(self.romm), ["snes/EarthBound (USA).sfc"])

    def test_config_and_systems(self):
        self.all("--system", "nes,snes", "config", "set", "--prefer", "japan")
        self.assertEqual([cli.settings(SYSTEMS[s])["prefer"] == "japan" for s in ("nes", "snes", "wii")],
                         [True, True, False])
        out = self.all("systems")[1]
        self.assertRegex(out, r"(?m)^snes +Super Nintendo +\d{4} +yes +no +yes$")
        self.assertRegex(out, r"(?m)^gba +Game Boy Advance +\d{4} +no +no +yes$")
        self.assertIn(f"{len(SYSTEMS)} systems", out)

    def test_command_that_a_system_does_not_have(self):
        self.assertIn("zip is not for them: neogeo", self.all("--system", "nes,neogeo", "zip")[1])
        out = self.all("--system", "nes,snes", "convert")
        self.assertTrue(out[0])
        self.assertRegex(out[1], "(?s)these games are small already.*It is for: .*gamecube")

    def test_search_without_results_is_not_a_failure(self):
        out = self.all("--system", "nes,snes", "search", "metroid")[1]
        self.assertIn("2 of 2 systems done", out)


class Favorites(Base):
    def setUp(self):
        super().setUp()
        shutil.copytree(ROOT / "lists", self.root / "lists")
        shutil.copy(ROOT / "folders.ini", self.root)
        patch = mock.patch.object(cli, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)
        self.last = core.read_list(ROOT / "lists/snes.txt")[-1][0]
        for name in ("Super Mario World", "Super Metroid", self.last):
            self.put(self.src, f"{name} (USA).sfc")

    def fav(self, *args):
        return run(cli.main, "snes", ["favorites", *args])

    def test_copy_takes_them_and_prune_keeps_them(self):
        self.assertIn("To copy: 1 games", self.tool("snes", "copy", "--top", "1")[1])
        self.assertIn(f"added: {self.last}", self.fav("add", self.last.upper())[1])
        out = self.tool("snes", "copy", "--top", "1", "--apply")[1]
        self.assertLess(out.index(self.last), out.index("Super Mario World"))  # first, in case there is little room
        self.assertEqual(self.names(self.dst), sorted([f"{self.last} (USA).sfc", "Super Mario World (USA).sfc"]))
        self.assertIn("To move out: 0", self.tool("snes", "prune", "--top", "1")[1])
        self.assertIn("Top 1 and 1 favorite: 2 in dst", self.tool("snes", "list", "--top", "1")[1])
        self.assertIn("0 of the top 1 and 1 favorite missing", self.tool("snes", "missing", "--top", "1")[1])
        self.assertEqual(self.fav("remove", self.last)[0], 0)
        self.assertIn("To move out: 1", self.tool("snes", "prune", "--top", "1")[1])

    def test_a_favorite_in_the_top_is_not_counted_twice(self):
        self.fav("add", "Super Mario World")
        self.assertIn("\nTop 1: 1 in src", self.tool("snes", "list", "--top", "1")[1])
        self.assertIn("[favorite", self.tool("snes", "list", "--top", "1")[1])

    def test_favorites_that_are_not_in_the_collection(self):
        self.fav("add", "Demon's Crest", "Super Metroid")
        out = self.tool("snes", "copy", "--top", "1")[1]
        self.assertNotIn("Demon's Crest", out)
        self.assertIn("1 favorite is not in the collection", out)
        self.assertIn("missing --top 1", out)
        self.assertIn("Demon's Crest  [favorite", self.tool("snes", "missing", "--top", "1")[1])

    def test_title_copies_only_that_game(self):
        self.fav("add", self.last)
        self.assertIn("To copy: 1 games", self.tool("snes", "copy", "--title", "Super Metroid")[1])

    def test_edit(self):
        code, out = self.fav("add", "Super Metroidd")
        self.assertEqual(code, 1)
        self.assertIn("similar: Super Metroid", out)
        self.assertFalse((self.root / "favorites").exists())
        self.fav("add", "--anyway", "My Translated Game")
        self.fav("add", "Super Probotector - Alien Rebels", "Super Metroid")
        self.assertIn("already a favorite", self.fav("add", "super metroid")[1])
        file = self.root / "favorites/snes.txt"
        file.write_text(file.read_text() + "# mine\n")
        self.assertRegex(self.fav("list")[1], r"My Translated Game  \[not on the list\]\nContra III.*number \d+ on the list")
        self.assertEqual(self.fav("remove", "Contra III - The Alien Wars", "Nothing")[0], 1)
        self.assertEqual(file.read_text().splitlines()[1:], ["My Translated Game", "Super Metroid", "# mine"])

    def test_title_far_down_the_list(self):
        out = self.tool("snes", "copy", "--title", self.last)[1]
        self.assertIn(f'favorites add "{self.last}"', out)
        self.assertNotIn("prune would", self.tool("snes", "copy", "--title", "Super Metroid")[1])

    def test_top_all(self):
        out = self.tool("snes", "copy", "--top", "all")[1]
        self.assertIn("To copy: 3 games", out)
        self.assertNotIn("all of them are used", out)
        self.assertIn("is not a number", self.tool("snes", "copy", "--top", "many")[1])


class Config(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(cli, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)
        self.file = self.root / "config.ini"

    def config(self, system, *args):
        return run(cli.main, system, ["config", *args]) if system else run(cli.config_all, list(args))

    def test_set_view_unset(self):
        games = self.root / "Collection/Nintendo/Old/Games"
        games.mkdir(parents=True)
        self.assertEqual(self.config(None, "set", "--collection", str(self.root / "Collection"),
                                     "--rom-destination", str(self.dst))[0], 0)
        code, out = self.config("snes", "set", "--src", "Nintendo/Old/Games", "--prefer", "europe,usa")
        self.assertEqual(code, 0, out)
        self.assertNotIn("does not exist", out)
        conf = cli.settings(SYSTEMS["snes"])
        self.assertEqual((conf["src"], conf["prefer"]), ("Nintendo/Old/Games", "europe,usa"))
        self.assertNotEqual(cli.settings(SYSTEMS["nes"])["prefer"], "europe,usa")
        out = self.config("snes", "view")[1]
        self.assertRegex(out, r"src +Nintendo/Old/Games +config.ini \[snes\]")
        self.assertRegex(out, r"romm .*config.ini \[DEFAULT\]")
        self.assertRegex(out, r"owner .*built in")
        self.assertRegex(out, r"destination_folders .*folders.ini")
        self.assertIn(str(games), out)
        self.assertIn("snes has its own: src, prefer", self.config(None, "view")[1])
        self.assertIn("keep their own prefer: snes", self.config(None, "set", "--prefer", "japan")[1])
        self.config("snes", "unset", "--prefer")
        self.assertEqual(cli.settings(SYSTEMS["snes"])["prefer"], "japan")

    def test_comments_and_other_lines_stay(self):
        self.file.write_text("# mine\n[DEFAULT]\n# where\ncollection = /a\nprefer = usa,\n  japan\n\n"
                             "# Example\n# [psp]\n# src = x\n[nes]\nsrc = /b\n")
        self.config(None, "set", "--prefer", "europe", "--keep-free", "10")
        self.config("snes", "set", "--destination-folders", "best, snes")
        self.assertEqual(self.file.read_text(),
                         "# mine\n[DEFAULT]\n# where\ncollection = /a\nprefer = europe\nkeep_free = 10\n\n"
                         "# Example\n# [psp]\n# src = x\n[nes]\nsrc = /b\n\n[destination folders]\nsnes = best, snes\n")
        self.assertEqual(cli.folder_names(SYSTEMS["snes"], cli.settings(SYSTEMS["snes"]), cli.IN_DESTINATION), ["best", "snes"])

    def test_wrong_values_change_nothing(self):
        for args in (["--owner", "me"], ["--keep-free", "120"], ["--prefer", "usa,moon"], ["--layout", "{region}/x"],
                     ["--collection", "here"], ["--destination-folders", "a/b"], ["--src", " "], [], ["--nope", "x"]):
            self.assertTrue(self.config("snes", "set", *args)[0], args)
        self.assertTrue(self.config(None, "set", "--src", "/x")[0])
        self.assertFalse(self.file.exists())

    def test_repairs_a_wrong_value(self):
        self.file.write_text("[snes]\nkeep_free = lots\n")
        self.assertEqual(self.config("snes", "set", "--keep-free", "5")[0], 0)
        self.assertEqual(self.file.read_text(), "[snes]\nkeep_free = 5\n")


class Dos(Base):
    def packed(self, path):
        """The files in the inner zip."""
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.namelist(), [path.name])
            with zipfile.ZipFile(io.BytesIO(z.read(path.name))) as inner:
                return sorted(inner.namelist())

    def zip(self, base, name, *files):
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:
            for f in files:
                z.writestr(f, b"x")
        return path

    def dos(self, command, *args):
        removed = ["--removed", str(self.root / "removed")] if command in ("copy", "prune", "undo") else []
        return self.tool("dos", command, *removed, *args)

    def test_copy_packs_what_is_not_right(self):
        self.put(self.src, "Alone_In_The_Dark.pc/INDARK.EXE")
        self.put(self.src, "Alone_In_The_Dark.pc/dosbox.bat")
        self.put(self.src, "Alone_In_The_Dark.pc/DATA/TOOL.EXE")
        self.put(self.src, "A/Doom/DOOM.EXE")
        self.zip(self.src, "Lemmings (1991).zip", "LEMMINGS.EXE")
        self.zip(self.src, "Prince of Persia.zip", "Prince of Persia.zip")
        self.zip(self.src, "Loom.zip", "readme.txt")
        self.put(self.src, "Syndicate.zip", b"broken")
        before = self.names(self.src)
        out = self.dos("copy")[1]
        self.assertIn("will be packed, starts by itself", out)
        self.assertIn("no DOS program inside", out)
        self.assertEqual(self.names(self.dst), [])
        code, out = self.dos("copy", "--apply")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.names(self.dst), ["Alone In The Dark.zip", "Doom.zip", "Lemmings (1991).zip", "Prince of Persia.zip"])
        self.assertEqual(self.names(self.src), before)
        self.assertEqual(self.packed(self.dst / "Alone In The Dark.zip"),
                         ["AUTOBOOT.DBP", "DATA/TOOL.EXE", "INDARK.EXE", "dosbox.bat"])
        self.assertEqual(self.packed(self.dst / "Doom.zip"), ["DOOM.EXE"])
        self.assertEqual(self.packed(self.dst / "Lemmings (1991).zip"), ["LEMMINGS.EXE"])
        self.assertEqual((self.dst / "Prince of Persia.zip").read_bytes(), (self.src / "Prince of Persia.zip").read_bytes())
        self.assertIn("To copy: 0", self.dos("copy")[1])

    FILES = {"DOOM.EXE": b"game" * 999, "dosbox.bat": b"c:\r\ndoom\r\n", "DATA/A.WAD": b"\0\1\2" * 5000}

    def tree(self, folder):
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    def sources(self):
        """The same game as a folder, as a normal zip and as a zip inside a zip."""
        for name, data in self.FILES.items():
            self.put(self.src / "folder", f"Doom.pc/{name}", data)
        (self.src / "folder/Doom.pc/SAVE").mkdir()
        (self.src / "zip").mkdir()
        with zipfile.ZipFile(self.src / "zip/Doom.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in self.FILES.items():
                z.writestr(name, data)
            z.writestr("SAVE/", b"")
        (self.src / "packed").mkdir()
        with zipfile.ZipFile(self.src / "packed/Doom.zip", "w") as z:
            z.write(self.src / "zip/Doom.zip", "Doom.zip")

    def test_every_form_for_every_engine(self):
        self.sources()
        start = {"AUTOBOOT.DBP": b"C:\\DOSBOX.BAT\r\n"}
        for form in ("folder", "zip", "packed"):
            before = self.tree(self.src)
            for engine in ("romm", "retroarch", "dosbox"):
                with self.subTest(form=form, engine=engine):
                    out = self.root / f"{form}-{engine}"
                    code, text = run(cli.main, "dos", ["copy", "--target", engine, "--src", str(self.src / form), "--dst",
                                     str(out), "--keep-free", "0", "--removed", str(self.root / "r"), "--apply"])
                    self.assertEqual(code, 0, text)
                    if engine == "dosbox":
                        self.assertEqual([p.name for p in out.iterdir()], ["Doom.pc"])
                        self.assertEqual(self.tree(out / "Doom.pc"), self.FILES)
                        self.assertTrue((out / "Doom.pc/SAVE").is_dir())
                        continue
                    self.assertEqual([p.name for p in out.iterdir()], ["Doom.zip"])
                    data = (out / "Doom.zip").read_bytes()
                    if engine == "romm":
                        with zipfile.ZipFile(io.BytesIO(data)) as z:
                            self.assertEqual(z.namelist(), ["Doom.zip"])
                            data = z.read("Doom.zip")
                    with zipfile.ZipFile(io.BytesIO(data)) as z:
                        found = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
                        self.assertIn("SAVE/", z.namelist())
                    # a game that is packed already is copied as it is
                    self.assertEqual(found, self.FILES if (form, engine) == ("packed", "romm") else {**self.FILES, **start})
            self.assertEqual(self.tree(self.src), before)

    def test_other_engines_never_write_to_romm(self):
        self.put(self.src, "Doom.pc/DOOM.EXE")
        self.assertIn("needs --dst", run(cli.main, "dos", ["copy", "--target", "dosbox", "--src", str(self.src)])[1])
        self.assertIn("full path", run(cli.main, "dos", ["copy", "--target", "dosbox", "--src", str(self.src), "--dst", "dos"])[1])

    def test_zip_the_collection_and_back(self):
        self.sources()
        self.put(self.src, "Loom.pc/readme.txt")
        away = self.root / "away"
        before = self.names(self.src)
        args = ["zip", "--src", str(self.src), "--to-delete", str(away)]
        self.assertIn("1 to zip", run(cli.main, "dos", args)[1])
        self.assertEqual(self.names(self.src), before)
        with mock.patch.object(cli, "ROOT", self.root):
            shutil.copytree(ROOT / "lists", self.root / "lists")
            code, out = run(cli.main, "dos", [*args, "--apply"])
            self.assertEqual(code, 0, out)
            self.assertEqual(self.names(self.src), ["Loom.pc/readme.txt", "folder/Doom.zip", "packed/Doom.zip", "zip/Doom.zip"])
            with zipfile.ZipFile(self.src / "folder/Doom.zip") as z:
                self.assertIsNone(z.testzip())
                self.assertIn("SAVE/", z.namelist())
                self.assertEqual(z.read("DATA/A.WAD"), self.FILES["DATA/A.WAD"])
            run(cli.main, "dos", ["revert", str(next((self.root / "logs").iterdir())), "--apply"])
        self.assertEqual(self.names(self.src), before)
        self.assertTrue((self.src / "folder/Doom.pc/SAVE").is_dir())

    def test_zip_that_differs_changes_nothing(self):
        self.sources()
        before = self.names(self.src)
        with mock.patch.object(cli, "ROOT", self.root), mock.patch("romtop.dos.same_content", return_value=False):
            code = run(cli.main, "dos", ["zip", "--src", str(self.src), "--to-delete", str(self.root / "away"), "--apply"])[0]
        self.assertEqual(code, 1)
        self.assertEqual(self.names(self.src), before)

    def test_no_autostart_and_strange_zips(self):
        self.sources()
        out = self.root / "out"
        out.mkdir()
        run(cli.main, "dos", ["copy", "--no-autostart", "--target", "retroarch", "--src", str(self.src / "folder"),
                              "--dst", str(self.root / "plain"), "--keep-free", "0", "--apply"])
        with zipfile.ZipFile(self.root / "plain/Doom.zip") as z:
            self.assertNotIn("AUTOBOOT.DBP", z.namelist())
        bad = self.zip(self.src / "odd", "Doom.zip", "..\\..\\evil.txt", "GAME\\DOOM.EXE", "../up.txt")
        run(cli.main, "dos", ["copy", "--target", "dosbox", "--src", str(bad.parent), "--dst", str(out / "odd"),
                              "--keep-free", "0", "--apply"])
        self.assertEqual(self.names(out), ["odd/Doom.pc/GAME/DOOM.EXE", "odd/Doom.pc/evil.txt", "odd/Doom.pc/up.txt"])

    def test_loose_program_next_to_the_games(self):
        for n in ("Games/start.bat", "Games/Doom.pc/DOOM.EXE", "Games/Lemmings.pc/L.EXE",
                  "More/tool.exe", "More/Loom.pc/LOOM.EXE"):
            self.put(self.src, n)
        self.assertIn("3 to copy", self.dos("copy")[1])

    def test_says_what_it_did_find(self):
        self.put(self.src, "My Own Game.pc/GAME.EXE")
        self.assertIn("has for example: My Own Game", self.dos("copy")[1])
        self.zip(self.src, "Doom.zip", "Doom.zip")
        self.zip(self.dst, "Doom.zip", "Doom.zip")
        self.assertIn("1 games that are in RomM already are not shown", self.dos("copy")[1])

    def test_repacks_what_is_in_romm(self):
        self.put(self.src, "Doom.pc/DOOM.EXE")
        self.put(self.dst, "Doom.pc/DOOM.EXE")
        self.zip(self.dst, "Lemmings.zip", "LEMMINGS.EXE")
        before = self.names(self.dst)
        self.assertIn("To repack: 2", self.dos("copy")[1])
        self.assertEqual(self.names(self.dst), before)
        self.assertEqual(self.dos("copy", "--apply")[0], 0)
        self.assertEqual(self.names(self.dst), ["Doom.zip", "Lemmings.zip"])
        self.assertEqual(self.packed(self.dst / "Lemmings.zip"), ["LEMMINGS.EXE"])
        self.assertEqual(self.names(self.root / "removed"), [f"{self.dst.name}-before-packing/{n}" for n in before])
        self.assertIn("Nothing to put back", self.dos("undo")[1])
        self.assertNotIn("To repack", self.dos("copy")[1])

    def test_missing_list_search_and_prune(self):
        self.put(self.src, "Doom.pc/DOOM.EXE")
        self.put(self.src, "My Own Game.pc/GAME.EXE")
        self.put(self.src, "Syndicate.zip", b"broken")
        self.put(self.dst, "Doom.pc/DOOM.EXE")
        self.put(self.dst, "My Own Game.pc/GAME.EXE")
        out = self.root / "wanted.txt"
        self.assertIn("99 of the top 100 missing", self.dos("missing", "--top", "100", "-o", str(out))[1])
        self.assertNotIn("DOOM\n", out.read_text())
        self.assertIn("Lemmings\n", out.read_text())
        self.assertIn("Syndicate", out.read_text())
        self.assertIn("in dst      DOOM", self.dos("list")[1])
        self.assertIn("in src  Doom.pc", self.dos("search", "doom")[1])
        self.dos("prune", "--apply")
        self.assertEqual(self.names(self.dst), ["Doom.pc/DOOM.EXE"])
        self.dos("undo", "--apply")
        self.assertEqual(len(self.names(self.dst)), 2)

    def test_found_in_the_pc_folder(self):
        base = self.root / "Collection"
        for n in ("PC/dos/Doom.pc/DOOM.EXE", "Microsoft/Xbox/x.iso"):
            self.put(base, n)
        conf = cli.settings(SYSTEMS["dos"])
        conf["collection"] = str(base)
        self.assertEqual(cli.find_src(SYSTEMS["dos"], None, conf), (base / "PC/dos").resolve())

    def test_pack(self):
        self.put(self.src, "One.pc/DATA.DAT")
        self.put(self.src, "One.pc/GAME/GAME.EXE")
        self.put(self.src, "One.pc/dosbox.bat")
        self.put(self.src, "Two.pc/GAME.EXE")
        self.put(self.src, "Text.pc/readme.txt")
        out = self.root / "packed"
        run(cli.main, "dos", ["pack", str(self.src), str(out)])
        self.assertFalse(out.exists())
        run(cli.main, "dos", ["pack", str(self.src), str(out), "--apply"])
        self.assertEqual(self.names(out), ["One.zip", "Two.zip"])
        with zipfile.ZipFile(out / "One.zip") as z:
            self.assertEqual(z.namelist(), ["One.zip"])
            with zipfile.ZipFile(io.BytesIO(z.read("One.zip"))) as inner:
                self.assertIn("AUTOBOOT.DBP", inner.namelist())
                self.assertIn("GAME/GAME.EXE", inner.namelist())
        code, text = run(cli.main, "dos", ["pack", str(out), str(self.root / "again"), "--apply"])
        self.assertIn("already packed", text)

    def test_zip_and_pack_leave_system_files_out(self):
        for f in ("DOOM.EXE", ".DS_Store", "._DOOM.EXE", "__MACOSX/x", "SAVE/Thumbs.db"):
            self.put(self.src, f"Doom.pc/{f}")
        part = self.dst / "x.zip"
        dos.zip_folder(self.src / "Doom.pc", part)
        with zipfile.ZipFile(part) as z:
            self.assertEqual(z.namelist(), ["DOOM.EXE"])

    def test_same_content(self):
        folder, part = self.src / "Doom.pc", self.dst / "x.zip"
        game = self.put(self.src, "Doom.pc/DOOM.EXE", b"one")
        dos.zip_folder(folder, part)
        self.assertTrue(dos.same_content(folder, part))
        game.write_bytes(b"two")
        self.assertFalse(dos.same_content(folder, part))
        game.write_bytes(b"one")
        extra = self.put(self.src, "Doom.pc/NEW.DAT")
        self.assertFalse(dos.same_content(folder, part))
        extra.unlink()
        with zipfile.ZipFile(part, "a") as z:
            z.writestr("OTHER.DAT", b"x")
        self.assertFalse(dos.same_content(folder, part))

    def test_start_file_comes_and_goes(self):
        game = self.zip(self.src, "Doom.zip", "DOOM.EXE", "dosbox.bat")
        start, plain, folder = self.dst / "a.zip", self.dst / "b.zip", self.dst / "Doom.pc"
        dos.build(game, start, "Doom", "retroarch")
        with zipfile.ZipFile(start) as z:
            self.assertEqual(z.read("AUTOBOOT.DBP"), dos.START[1])
        dos.build(start, plain, "Doom", "retroarch", autostart=False)
        with zipfile.ZipFile(plain) as z:
            self.assertEqual(sorted(z.namelist()), ["DOOM.EXE", "dosbox.bat"])
        dos.build(start, folder, "Doom", "dosbox")
        self.assertEqual(self.names(folder), ["DOOM.EXE", "dosbox.bat"])

    def test_folder_entries_and_impossible_dates(self):
        game = self.src / "Doom.zip"
        with zipfile.ZipFile(game, "w") as z:
            z.writestr("SAVE/", b"")
            z.writestr("DOOM.EXE", b"x")
        data = game.read_bytes()
        with zipfile.ZipFile(game) as z:
            real = z.infolist()[1].date_time
        with mock.patch("time.mktime", side_effect=OverflowError):
            dos.unzip(game, self.dst / "Doom.pc")
        self.assertTrue((self.dst / "Doom.pc/SAVE").is_dir())
        self.assertEqual(self.names(self.dst), ["Doom.pc/DOOM.EXE"])
        self.assertEqual((game.read_bytes(), len(real)), (data, 6))

    def test_broken_games_are_never_built(self):
        bad = self.put(self.src, "Doom.zip", b"not a zip")
        with self.assertRaisesRegex(OSError, "cannot read it"):
            dos.build(bad, self.dst / "x", "Doom", "romm")
        good = self.zip(self.src, "Loom.zip", "LOOM.EXE")
        with mock.patch.object(dos.shutil, "copyfile", side_effect=RuntimeError("encrypted")):
            with self.assertRaisesRegex(OSError, "cannot unpack it .encrypted"):
                dos.build(good, self.dst / "x", "Loom", "romm")
        out = self.dos("copy", "--title", "Doom", "--apply")[1]
        self.assertIn("unusable", out)
        self.assertEqual(self.names(self.dst), [])

    def test_size_as_a_folder(self):
        with zipfile.ZipFile(self.src / "Doom.zip", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("DOOM.EXE", b"x" * 5000)
        self.assertEqual(dos.unpacked_size(self.src / "Doom.zip"), 5000)
        self.put(self.src, "Loom.pc/LOOM.EXE", b"x" * 300)
        self.assertEqual(dos.unpacked_size(self.src / "Loom.pc"), 300)

    def test_pack_mistakes(self):
        def pack(*args):
            return run(cli.main, "dos", ["pack", *map(str, args)])

        for n in ("One", "Two", "Three"):
            self.put(self.src, f"{n}.pc/GAME.EXE")
        out = self.root / "packed"
        self.assertIn("folder not found", pack(self.root / "nothing", out)[1])
        self.assertIn("outside the source folder", pack(self.src, self.src / "out")[1])
        self.assertIn("1 to pack", pack(self.src, out, "--limit", "1")[1])
        self.assertIn("1 packed", pack(self.src, out, "--limit", "1", "--apply")[1])
        self.assertIn("2 packed (0 start by themselves), 1 skipped", pack(self.src, out, "--apply")[1])

        def fail(game, part, *args):
            part.write_bytes(b"half")
            raise OSError("disk full")

        with mock.patch.object(dos, "build", fail):
            self.assertIn("cannot read or write it (disk full)", pack(self.src, self.root / "again", "--apply")[1])
        self.assertEqual(self.names(self.root / "again"), [])

    def test_repack_failures_keep_the_old_game(self):
        self.zip(self.dst, "Doom.zip", "DOOM.EXE")
        self.put(self.src, "Doom.pc/DOOM.EXE")
        old = (self.dst / "Doom.zip").read_bytes()
        with mock.patch.object(dos, "build", side_effect=OSError("disk full")):
            code, out = self.dos("copy", "--title", "Doom", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("disk full", out)
        self.put(self.root, "removed/romm-before-packing/Doom.zip", b"from before")
        code, out = self.dos("copy", "--title", "Doom", "--apply")
        self.assertIn("an older version is in", out)
        self.assertEqual(self.names(self.dst), ["Doom.zip"])
        self.assertEqual((self.dst / "Doom.zip").read_bytes(), old)
        shutil.rmtree(self.root / "removed")
        self.put(self.dst, "Loom.pc/LOOM.EXE")
        self.zip(self.src, "Loom.zip", "LOOM.EXE")
        self.put(self.dst, "Loom.zip", b"broken")
        self.assertIn("already exists in RomM", self.dos("copy", "--title", "Loom", "--apply")[1])
        self.assertEqual((self.dst / "Loom.zip").read_bytes(), b"broken")


class WhenItGoesWrong(Base):
    """Full disks, Ctrl+C, missing folders and typing mistakes. Nothing may get lost or stay half finished."""
    GAME, OTHER = "Super Metroid (USA).sfc", "Chrono Trigger (USA).sfc"

    def setUp(self):
        super().setUp()
        self.put(self.src, self.GAME)
        self.put(self.src, self.OTHER)

    def says(self, text, system, *args):
        code, out = run(cli.main, system, [str(a) for a in args])
        self.assertTrue(code, f"should fail: {args}")
        self.assertIn(text, out)

    def ini(self, text):
        (cli.ROOT / "config.ini").write_text(text)

    def test_failed_copy_leaves_nothing_behind(self):
        real = shutil.copyfile

        def full(a, b):
            if Path(a).name != self.GAME:
                return real(a, b)
            Path(b).write_bytes(b"half")
            raise OSError(28, "No space left on device")

        with mock.patch.object(cli.shutil, "copyfile", full):
            code, out = self.tool("snes", "copy", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("No space left", out)
        self.assertIn("1 copied, 1 failed", out)
        self.assertEqual(self.names(self.dst), [self.OTHER])  # the other game was still copied
        self.assertEqual(self.tool("snes", "copy", "--apply")[0], 0)
        self.assertEqual(self.names(self.dst), [self.OTHER, self.GAME])

    def test_copy_with_another_size_fails(self):
        with mock.patch.object(cli.shutil, "copyfile", lambda a, b: Path(b).write_bytes(b"short")):
            self.assertIn("has another size after copying", self.tool("snes", "copy", "--apply")[1])
        self.assertEqual(self.names(self.dst), [])

    def test_stopped_copy_leaves_nothing_behind(self):
        for n in (1, 2):
            self.put(self.src, f"Final Fantasy VII (USA) (Disc {n}).chd")
        real, seen = shutil.copyfile, []

        def stop(a, b):
            seen.append(a)
            if len(seen) == 2:
                raise KeyboardInterrupt
            return real(a, b)

        with mock.patch.object(cli.shutil, "copyfile", stop):
            code, out = self.tool("psx", "copy", "--apply")
        self.assertIn("Stopped. Run it again to continue", out)
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_name_that_is_taken(self):
        (self.dst / self.GAME).mkdir()  # an empty folder is not a game, but it has the name
        self.assertIn("this name already exists in the destination", self.tool("snes", "copy", "--apply")[1])
        self.assertTrue((self.dst / self.GAME).is_dir())

    def test_owner_when_run_as_root(self):
        for uid, calls in ((0, 2), (1000, 0)):
            shutil.rmtree(self.dst)
            with mock.patch.object(cli.os, "geteuid", lambda: uid), mock.patch.object(cli.os, "chown") as chown:
                self.tool("snes", "copy", "--title", "Super Metroid", "--owner", "12:34", "--apply")
            self.assertEqual(chown.call_count, calls)  # the new folder and the game
            for c in chown.call_args_list:
                self.assertEqual(c.args[1:], (12, 34))

    def test_folders_that_cannot_work(self):
        no = self.root / "no"
        s = ["--src", self.src]
        self.says("collection folder not found", "snes", "copy", "--src", no, "--dst", self.dst)
        self.says("folder not found", "snes", "copy", *s, "--dst", no / "deeper")
        self.says("must not contain each other", "snes", "copy", *s, "--dst", self.src / "RomM")
        self.says("RomM folder not found", "snes", "prune", *s, "--dst", no)
        self.ini(f"[DEFAULT]\ncollection = {no}\nrom_destination = {no}\n")
        self.says("Is the NAS mounted?", "snes", "missing")
        self.says("RomM library not found", "snes", "undo")
        self.ini(f"[DEFAULT]\nrom_destination = {self.dst}\n")
        self.says("is in the RomM library", "snes", "copy", *s, "--target", "retroarch", "--dst", self.dst / "x")

    def test_empty_folders(self):
        empty = self.root / "empty"
        empty.mkdir()
        for command in (["check"], ["zip"], ["organize"], ["missing"], ["organize", "--layout", "Games/{region}"]):
            self.says("no games found", "snes", *command, "--src", empty)

    def test_typing_mistakes(self):
        s = ["--src", self.src, "--dst", self.dst]
        self.says("--title needs a name", "snes", "copy", *s, "--title", "!!!")
        self.says("at least one letter", "snes", "search", *s, "???")
        self.says("--top must be 1 or more", "snes", "list", *s, "--top", "0")
        self.says("cannot tell the format", "snes", "list", *s, "-o", "result.doc")
        self.says("folder not found", "snes", "list", *s, "-o", self.root / "no/result.txt")
        self.says("unknown region: moon", "snes", "missing", "--src", self.src, "--region", "moon")
        self.says("log not found", "snes", "revert", "nothing.jsonl")
        self.says("give the title of a game", "snes", "favorites", "add", "# Zelda")

    def test_zip_never_overwrites_an_older_original(self):
        away = self.root / "away"
        self.put(away, f"snes/{self.GAME}", b"from before")
        self.put(away, "dos/Doom.pc/DOOM.EXE", b"from before")
        dos_src = self.root / "dos"
        self.put(dos_src, "Doom.pc/DOOM.EXE")
        for system, src in (("snes", self.src), ("dos", dos_src)):
            code, out = run(cli.main, system, ["zip", "--src", str(src), "--to-delete", str(away), "--apply"])
            self.assertEqual(code, 1)
            self.assertIn("already exists", out)
        self.assertEqual((away / "snes" / self.GAME).read_bytes(), b"from before")
        self.assertTrue((self.src / self.GAME).is_file())
        self.assertEqual(self.names(dos_src), ["Doom.pc/DOOM.EXE"])

    def test_dos_copy_after_an_older_one_that_was_stopped(self):
        self.put(self.src, "Doom.pc/DOOM.EXE")
        out = self.root / "out"
        self.put(out, ".Doom.pc.part/HALF.EXE")
        run(cli.main, "dos", ["copy", "--target", "dosbox", "--title", "Doom", "--src", str(self.src), "--dst", str(out),
                              "--keep-free", "0", "--apply"])
        self.assertEqual(self.names(out), ["Doom.pc/DOOM.EXE"])

    def test_two_names_of_one_game(self):
        self.put(self.src, "Contra III - The Alien Wars (USA).sfc")
        out = self.tool("snes", "copy", "--title", "Contra III - The Alien Wars",
                        "--title", "Super Probotector - Alien Rebels")[1]
        self.assertIn("To copy: 1 games", out)

    def test_game_with_missing_tracks_is_not_copied(self):
        self.put(self.src, "Crash Bandicoot (USA).cue", b'FILE "gone.bin" BINARY\n')
        out = self.tool("psx", "copy", "--title", "Crash Bandicoot", "--incomplete", "--apply")[1]
        self.assertIn("tracks are missing", out)
        self.assertEqual(self.names(self.dst), [])

    def test_no_access_and_other_errors(self):
        for error, text in ((PermissionError(13, "no", "/secret"), "has no access to /secret"),
                            (OSError(5, "Input/output error"), "Input/output error")):
            with mock.patch.object(core, "index", side_effect=error):
                self.assertIn(text, self.tool("snes", "list")[1])

    def test_unreadable_folder_is_an_error(self):
        def walk(folder, onerror):
            onerror(PermissionError(13, "no", str(self.src / "USA")))
            return iter(())

        with mock.patch.object(core.os, "walk", walk):
            self.assertIn("has no access", self.tool("snes", "copy")[1])

    def test_closed_pipe(self):
        class Out(io.StringIO):
            def fileno(self):
                return 1

        with mock.patch.object(core, "index", side_effect=BrokenPipeError), mock.patch.object(cli.os, "dup2") as dup, \
                contextlib.redirect_stdout(Out()), self.assertRaises(SystemExit) as e:
            cli.main("snes", ["list", "--src", str(self.src), "--dst", str(self.dst)])
        self.assertEqual((e.exception.code, dup.call_count), (0, 1))

    def test_undo_never_overwrites(self):
        self.put(self.removed, f"romm/{self.GAME}", b"old")
        self.put(self.dst, self.GAME, b"new")
        self.assertIn("skipped, already there", self.tool("snes", "undo", "--apply")[1])
        self.assertEqual((self.dst / self.GAME).read_bytes(), b"new")
        self.assertEqual(self.names(self.removed), [f"romm/{self.GAME}"])

    def test_other_disk(self):
        """Moving to another disk would be a slow copy that can stop halfway, so it is refused."""
        real, other = Path.stat, self.root / "other"
        other.mkdir()

        class Elsewhere:
            st_dev = -1

            def __init__(self, stat):
                self.stat = stat

            def __getattr__(self, name):
                return getattr(self.stat, name)

        def stat(path, **kw):
            s = real(path, **kw)
            return Elsewhere(s) if other == path or other in path.parents else s

        self.put(self.dst, "My Own Thing (USA).sfc")
        self.put(self.src, "USA/Super Metroid (USA).zip")
        before = self.names(self.src), self.names(self.dst)
        with mock.patch.object(Path, "stat", stat):
            self.says("on another disk", "snes", "prune", "--not-in-src", "--dst", self.dst, "--removed", other, "--apply")
            self.says("on another disk than the collection", "snes", "duplicates", "--src", self.src,
                      "--to-delete", other, "--apply")
        self.assertEqual((self.names(self.src), self.names(self.dst)), before)

    def test_duplicates_go_outside_the_games_folder(self):
        self.says("must be outside the games folder", "snes", "duplicates", "--src", self.src,
                  "--to-delete", self.src / "x", "--apply")

    def test_hidden_files_in_romm_are_ignored(self):
        self.put(self.dst, "@eaDir/x")
        self.put(self.dst, ".hidden")
        self.assertIn("RomM has no games here", self.tool("snes", "prune", "--not-in-src")[1])

    def test_search_without_romm(self):
        self.ini(f"[DEFAULT]\nrom_destination = {self.root / 'no'}\n")
        out = run(cli.main, "snes", ["search", "--src", str(self.src), "metroid"])[1]
        self.assertIn("only the collection is searched", out)
        self.assertIn(f"in src  {self.GAME}", out)

    def test_check_finds_games_without_a_region(self):
        self.put(self.src, "F-Zero.sfc")
        self.assertIn("no region: F-Zero.sfc", self.tool("snes", "check")[1])

    def test_revert_preview(self):
        home = self.root / "home"
        self.put(home, self.GAME)
        run(cli.main, "snes", ["organize", "--src", str(home), "--apply"])
        log = next((cli.ROOT / "logs").iterdir())
        out = run(cli.main, "snes", ["revert", f"logs/{log.name}"])[1]
        self.assertIn("1 files to move back. Add --apply", out)
        self.assertEqual(self.names(home), [f"USA/{self.GAME}"])
        self.put(home, self.GAME, b"in the way")
        self.assertIn("skipped:", run(cli.main, "snes", ["revert", str(log), "--apply"])[1])
        self.assertEqual((home / self.GAME).read_bytes(), b"in the way")

    def test_two_folders_with_the_same_name(self):
        base = self.root / "Collection"
        for n in ("My_SNES", "My-SNES"):
            self.put(base, f"Nintendo/{n}/{self.GAME}")
        self.ini(f"[DEFAULT]\ncollection = {base}\n[collection folders]\nsnes = my snes\n")
        self.says("have the same name", "snes", "missing")

    def test_config_mistakes(self):
        def config(*args):
            return run(cli.main, "snes", ["config", *args])[1]

        self.ini("no section\n")
        self.assertIn("config.ini has a mistake", config())
        self.ini("[snes]\nprefer = usa\n")
        self.assertIn("already set to usa", config("set", "--prefer", "usa"))
        self.assertIn("was not set", config("unset", "--owner"))
        self.assertIn("nothing to set", config("set"))
        self.assertIn("number from 0 to 99", config("set", "--keep-free", "lots"))
        self.assertIn("needs a value", config("set", "--prefer", " "))
        self.assertIn("this folder does not exist here", config("set", "--src", "Nintendo/Nothing"))
        for error, text in ((PermissionError(), "may not change"), (ValueError("edit it yourself"), "edit it yourself")):
            with mock.patch.object(cli.cfg, "write", side_effect=error):
                self.assertIn(text, config("set", "--prefer", "japan"))
        self.ini(f"[DEFAULT]\ncollection = {self.root / 'no'}\n")
        self.assertIn("collection not found", config())
        with mock.patch.object(cli, "config", side_effect=OSError("disk error")):
            self.assertIn("disk error", run(cli.config_all, [])[1])
        with mock.patch.object(cli, "FOLDERS", self.root / "no.ini"):
            self.assertIn("file not found", config())

    def test_old_names_in_config(self):
        old = "# mine\n[DEFAULT]\n# where\nromm = /old\nkeep_free = 5\n\n[snes]\nromm = /only/snes\n\n" \
              "[romm folders]\nsnes = best\nnes = famicom\n"
        self.ini(old)
        snes, nes = SYSTEMS["snes"], SYSTEMS["nes"]
        self.assertEqual([cli.settings(s)["rom_destination"] for s in (nes, snes)], ["/old", "/only/snes"])
        self.assertEqual(cli.folder_names(snes, cli.settings(snes), cli.IN_DESTINATION), ["best"])
        out = run(cli.config_all, [])[1]
        self.assertIn("romm in this file is the old name of rom_destination", out)
        self.assertIn("[romm folders] in this file is the old name of [destination folders]", out)
        self.assertRegex(out, r"rom_destination +/old +config.ini .DEFAULT.")
        self.assertIn("/old -> /new", run(cli.config_all, ["set", "--rom-destination", "/new"])[1])
        run(cli.main, "snes", ["config", "set", "--destination-folders", "top"])
        text = (cli.ROOT / "config.ini").read_text()
        self.assertEqual(text, "# mine\n[DEFAULT]\n# where\nkeep_free = 5\nrom_destination = /new\n\n[snes]\nromm = /only/snes\n\n"
                               "[romm folders]\nnes = famicom\n\n[destination folders]\nsnes = top\n")
        self.assertEqual(cli.folder_names(nes, cli.settings(nes), cli.IN_DESTINATION), ["famicom"])
        run(cli.main, "snes", ["config", "unset", "--rom-destination"])
        self.assertEqual(cli.settings(snes)["rom_destination"], "/new")
        self.ini("[DEFAULT]\nromm = /old\nrom_destination = /new\n")
        self.assertEqual(cli.settings(snes)["rom_destination"], "/new")  # the new name wins

    def test_target_that_is_not_set(self):
        for text in ("", "target =\n", "target = romm\n"):
            self.ini("[DEFAULT]\n" + text)
            self.assertEqual(cli.target_of(cli.settings(SYSTEMS["snes"])), "romm")

    def test_example_config(self):
        """The example has to work as it is, and has to name every setting that all systems share."""
        shutil.copy(ROOT / "config.example.ini", cli.ROOT / "config.ini")
        conf = cli.settings(SYSTEMS["snes"])
        given = cfg.read(cli.ROOT / "config.ini")["DEFAULT"]
        self.assertEqual(set(given), {name for name, _, _, shared in cfg.SETTINGS if shared})
        self.assertEqual(dict(given), {k: conf[k] for k in given})
        self.assertEqual(cfg.old_names(cli.ROOT / "config.ini"), [])

    def test_config_file_is_only_written_if_it_reads_back(self):
        self.assertEqual(cfg.edit("[nes]\na = 1\n", "snes", "a", None), "[nes]\na = 1\n")
        file = cli.ROOT / "config.ini"
        file.write_text("[snes]\n")
        with mock.patch.object(cfg, "edit", lambda text, *args: text), self.assertRaisesRegex(ValueError, "could not change"):
            cfg.write(file, {("snes", "prefer"): "usa"})
        self.assertEqual(file.read_text(), "[snes]\n")


class Reading(Base):
    def test_disc_names_and_ccd(self):
        for n, who in ((1, "Leon"), (2, "Claire")):
            self.put(self.src, f"Resident Evil 2 (USA) (Disc {n}) ({who}).chd")
        for ext in ("ccd", "img", "sub"):
            self.put(self.src, f"Tekken 3 (USA).{ext}")
        self.put(self.src, "Einhander (USA).ccd")
        self.put(self.src, "(USA).chd")  # no title at all
        out = self.tool("psx", "copy", "--title", "Resident Evil 2", "--title", "Tekken 3", "--title", "Einhander", "--apply")[1]
        self.assertIn("2 copied, 0 failed", out)
        self.assertIn("incomplete  Einhaender", out)
        self.assertEqual(len([n for n in self.names(self.dst) if n.startswith("Resident")]), 2)
        self.assertEqual(len([n for n in self.names(self.dst) if n.startswith("Tekken")]), 3)


    def test_duplicates_of_disc_images(self):
        self.put(self.src, "Tekken 3 (USA).ccd")
        self.put(self.src, "Tekken 3 (USA).img")
        self.put(self.src, "Tekken 3 (USA).cue", b'FILE "Tekken 3 (USA).img" BINARY\n')
        self.assertIn("0 games with extra copies", self.tool("psx", "duplicates")[1])  # one image, described twice
        self.put(self.src, "Final Fantasy VII (USA) (Disc 1).chd")
        self.put(self.src, "Final Fantasy VII (USA) (Disc 1).pbp")
        before = self.names(self.src)
        self.assertIn("no complete copy", self.tool("psx", "duplicates", "--apply")[1])
        self.assertEqual(self.names(self.src), before)


class Moves(AllSystems):
    """remove, sync, logs and revert."""
    def setUp(self):
        super().setUp()
        self.snes = self.romm / "snes"
        self.put(self.snes, "Chrono Trigger (USA).sfc")
        self.put(self.snes, "Super Metroid (Europe).sfc")
        self.put(self.snes, "My Own Game (USA).sfc")
        self.put(self.collection, "Nintendo/SNES/My Own Game (USA).sfc")
        self.put(self.snes, "Only Here (USA).sfc")
        with open(self.root / "config.ini", "a") as fh:
            fh.write(f"removed = {self.root / 'removed'}\n")
        (self.root / "favorites").mkdir()

    def one(self, *args):
        return self.all("--system", "snes", *args)

    def test_remove(self):
        before = self.names(self.romm)
        code, out = self.one("remove", "--title", "chrono trigger")
        self.assertRegex(out, r"Chrono Trigger is number \d+ on the list, so copy or sync can bring it back.*--keep-out")
        self.assertIn("Preview only", out)
        self.assertEqual(self.names(self.romm), before)
        self.one("favorites", "add", "Super Metroid")
        code, out = self.one("remove", "--title", "Super Metroid", "--title", "Nothing Like This", "--apply")
        self.assertEqual(code, 0)
        self.assertIn("Super Metroid is a favorite", out)
        self.assertIn("not found   Nothing Like This", out)
        self.assertEqual(self.names(self.root / "removed"), ["snes/Super Metroid (Europe).sfc"])
        self.assertEqual(self.one("undo", "--apply")[0], 0)
        self.assertEqual(self.names(self.romm), before)
        self.assertEqual(self.one("remove", "--title", "Nothing Like This")[0], 1)
        self.assertNotEqual(self.one("remove")[0], 0)  # never everything by accident
        self.assertIn("RomM folder not found", self.all("--system", "nes", "remove", "--title", "Metroid")[1])

    def test_keep_out(self):
        self.one("favorites", "add", "Chrono Trigger")
        out = self.one("remove", "--title", "Chrono Trigger", "--keep-out", "--apply")[1]
        self.assertIn("They stay out: Chrono Trigger", out)
        self.assertNotIn("Chrono Trigger", (self.root / "favorites/snes.txt").read_text())
        for command in ("copy", "sync"):
            self.one(command, "--apply")
            self.assertNotIn("snes/Chrono Trigger (USA).sfc", self.names(self.romm))
        self.one("favorites", "add", "Chrono Trigger")
        self.assertNotIn("\nChrono Trigger", (self.root / "excluded/snes.txt").read_text())
        self.one("copy", "--apply")
        self.assertIn("snes/Chrono Trigger (USA).sfc", self.names(self.romm))

    def test_sync(self):
        self.put(self.collection, "Nintendo/SNES/EarthBound (USA).sfc")
        before = self.names(self.romm)
        out = self.one("sync")[1]
        self.assertIn("EarthBound", out)
        self.assertIn("My Own Game", out)
        self.assertEqual(self.names(self.romm), before)
        code, out = self.one("sync", "--apply", "-o", str(self.root / "out.csv"))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.names(self.snes), ["Chrono Trigger (USA).sfc", "EarthBound (USA).sfc",
                                                 "Only Here (USA).sfc",  # it cannot be copied again, so it stays
                                                 "Super Metroid (Europe).sfc"])
        self.assertEqual(self.names(self.root / "removed"), ["snes/My Own Game (USA).sfc"])
        report = (self.root / "out.csv").read_text()
        self.assertIn("EarthBound", report)
        self.assertIn("My Own Game", report)

    def test_sync_of_more_systems(self):
        code, out = self.all("--system", "snes,nes", "sync", "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("2 of 2 systems done", out)
        self.assertEqual(self.names(self.romm / "nes"), ["Metroid (USA).nes"])
        self.assertIn("Left out, because RomM cannot play them", self.all("sync")[1])

    def test_sync_moves_nothing_out_if_copying_failed(self):
        self.put(self.collection, "Nintendo/SNES/EarthBound (USA).sfc")
        with mock.patch.object(cli.shutil, "copyfile", side_effect=OSError("disk")), \
                mock.patch.object(cli.shutil, "copy2", side_effect=OSError("disk")), \
                mock.patch.object(cli, "copy_files", side_effect=lambda *a: 1):
            code, out = self.one("sync", "--apply")
        self.assertTrue(code)
        self.assertIn("nothing is moved out", out)
        self.assertIn("snes/My Own Game (USA).sfc", self.names(self.romm))

    def test_logs_and_revert(self):
        self.assertIn("Nothing was moved yet", self.all("logs")[1])
        before = self.names(self.romm)
        self.one("sync", "--apply")
        out = self.all("logs")[1]
        self.assertRegex(out, r"prune +snes +1  yes ")
        self.assertIn("Nothing was moved yet", self.all("--system", "nes", "logs")[1])
        name = next((self.root / "logs").glob("*.jsonl")).stem
        self.assertIn("My Own Game (USA).sfc\n  -> ", self.all("logs", name)[1])
        self.assertIn("Add --apply", self.all("revert", name)[1])  # it finds the system by itself
        self.assertEqual(self.all("revert", name, "--apply")[0], 0)
        self.assertEqual(self.names(self.romm), before)
        self.assertRegex(self.all("logs")[1], r"prune +snes +1  no ")
        self.assertIn("not there any more", self.one("logs", name)[1])
        self.assertIn("0 files to move back", self.one("revert", name)[1])
        for command in ("logs", "revert"):
            self.assertIn("log not found: nothing", self.one(command, "nothing")[1])
            self.assertTrue(self.all(command, "nothing")[0])


class Verify(Base):
    def setUp(self):
        super().setUp()
        self.good, self.other = os.urandom(3072), os.urandom(3072)

    def dat(self, system, *roms, kind="libretro"):
        folder = cli.ROOT / "checksums" / system
        folder.mkdir(parents=True, exist_ok=True)
        if kind == "xml":
            text = "<datafile>" + "".join(
                f'<game name="x"><rom name="{n}" size="{len(d)}" crc="{zlib.crc32(d):08x}"/></game>' for n, d in roms)
            (folder / "a.xml").write_text(text + "</datafile>")
        else:
            (folder / "a.dat").write_text("\n".join(
                f'game (\n\trom ( name "{n}" size {len(d)} crc {zlib.crc32(d):08X} md5 0 )\n)' for n, d in roms))

    def zip(self, name, inside, data):
        p = self.src / name
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(inside, data)
        return p

    def verify(self, system, *args):
        return run(cli.main, system, ["verify", "--src", str(self.src), *args])

    def test_statuses(self):
        self.dat("snes", ("Chrono Trigger (USA).sfc", self.good), ("EarthBound (USA).sfc", self.other))
        self.zip("Chrono Trigger (USA).zip", "a.sfc", self.good)
        self.put(self.src, "Wrong (USA).sfc", self.other)
        self.put(self.src, "Hack (USA).sfc")
        self.put(self.src, "Empty (USA).sfc", b"")
        bad = self.zip("Super Metroid (USA).zip", "b.sfc", os.urandom(4096))
        data = bytearray(bad.read_bytes())
        data[200] ^= 255
        bad.write_bytes(data)
        self.put(self.src, "Secret of Mana (USA).zip", b"no zip")
        before = {n: (self.src / n).read_bytes() for n in self.names(self.src)}
        code, out = self.verify("snes", "-o", str(self.root / "v.json"))
        self.assertEqual(code, 0, out)
        for n, status in ((1, "good"), (1, "wrong name"), (1, "unknown"), (3, "broken")):
            self.assertRegex(out, rf"(?m)^ +{n} {status} ")
        self.assertIn("Wrong (USA).sfc  [this is EarthBound (USA)]", out)
        self.assertIn("EarthBound", (self.root / "v.json").read_text())
        self.assertEqual(before, {n: (self.src / n).read_bytes() for n in self.names(self.src)})
        # damaged files are not copied
        out = self.tool("snes", "copy", "--apply")[1]
        self.assertIn("damaged files are left out", out)
        self.assertEqual(self.names(self.dst), ["Chrono Trigger (USA).zip"])
        # rename, and back
        self.assertIn("Preview only", self.verify("snes", "--rename")[1])
        self.assertIn("Wrong (USA).sfc", self.names(self.src))
        self.assertEqual(self.verify("snes", "--rename", "--apply")[0], 0)
        self.assertIn("EarthBound (USA).sfc", self.names(self.src))
        log = next((cli.ROOT / "logs").glob("rename_*")).stem
        run(cli.main, "snes", ["revert", log, "--apply"])
        self.assertEqual(sorted(before), self.names(self.src))

    def test_only_reads_again_what_changed(self):
        self.dat("snes", ("Chrono Trigger (USA).sfc", self.good))
        p = self.put(self.src, "Chrono Trigger (USA).sfc", self.good)
        self.verify("snes")
        with mock.patch.object(verify, "checksums", side_effect=AssertionError):
            self.assertIn("1 good", self.verify("snes")[1])
            with self.assertRaises(AssertionError):
                self.verify("snes", "--again")
        p.write_bytes(self.other + b"x")
        self.assertIn("1 unknown", self.verify("snes")[1])
        p.write_bytes(b"")
        self.assertIn("1 broken", self.verify("snes")[1])
        self.assertTrue(verify.broken_files(cli.ROOT / "checksums/snes/results.json"))
        p.unlink()
        self.assertFalse(verify.broken_files(cli.ROOT / "checksums/snes/results.json"))

    def test_choose_games(self):
        self.dat("snes", ("Chrono Trigger (USA).sfc", self.good))
        for n in ("Chrono Trigger (USA).sfc", "Hack (USA).sfc"):
            self.put(self.src, n, self.good)
        for args in (("--title", "Chrono Trigger"), ("--top", "50")):
            out = self.verify("snes", *args)[1]
            self.assertIn("1 good", out)
            self.assertNotIn("Hack", out)
        self.assertIn("none of these games", self.verify("snes", "--title", "Super Metroid")[1])

    def test_headers_and_byte_order(self):
        body = b"\x80\x37\x12\x40" + os.urandom(3068)
        swapped = bytes(b for i in range(0, len(body), 2) for b in (body[i + 1], body[i]))
        little = bytes(b for i in range(0, len(body), 4) for b in reversed(body[i:i + 4]))
        for system, ext, forms in (("nes", "nes", [b"NES\x1a" + bytes(12) + body]), ("snes", "sfc", [bytes(512) + body]),
                                   ("lynx", "lnx", [b"LYNX" + bytes(60) + body]),
                                   ("atari7800", "a78", [b"\x01ATARI7800" + bytes(118) + body]),
                                   ("n64", "z64", [body, swapped, little])):
            self.dat(system, (f"Game (USA).{ext}", body))
            for form in forms:
                for quick in ((), ("--quick",)):
                    for zipped in (True, False):
                        shutil.rmtree(self.src)
                        self.src.mkdir()
                        if zipped:
                            self.zip("Game (USA).zip", f"x.{ext}", form)
                        else:
                            self.put(self.src, f"Game (USA).{ext}", form)
                        out = self.verify(system, "--again", *quick)[1]
                        if not (quick and zipped and system == "n64" and form != body):  # needs the content
                            self.assertIn("1 good", out, (system, quick, zipped))

    def test_xml_and_disc_tracks(self):
        self.dat("psx", ("Tekken 3 (USA) (Track 1).bin", self.good), ("Tekken 3 (USA) (Track 2).bin", self.other), kind="xml")
        self.put(self.src, "Tekken 3 (USA) (Track 1).bin", self.good)
        two = self.put(self.src, "Tekken 3 (USA) (Track 2).bin", self.other)
        cue = "".join(f'FILE "Tekken 3 (USA) (Track {n}).bin" BINARY\n  TRACK 0{n} AUDIO\n    INDEX 01 00:00:00\n' for n in (1, 2))
        self.put(self.src, "Tekken 3 (USA).cue", cue.encode())
        self.assertIn("1 good", self.verify("psx")[1])
        two.unlink()
        self.assertIn("1 broken", self.verify("psx")[1])

    def test_list_with_one_side_of_a_disk(self):
        self.dat("c64", ("Turrican (USA) (Side 2).nib", self.other), ("Elite (USA) (Side 1).nib", self.good),
                 ("Elite (USA) (Side 2).nib", self.good + b"x"))

        def disk(name, *files):
            with zipfile.ZipFile(self.src / f"{name}.zip", "w") as z:
                for n, d in files:
                    z.writestr(n, d)
        disk("Turrican (USA)", ("Turrican (USA) (Side 1).nib", self.good + b"1"), ("Turrican (USA) (Side 2).nib", self.other))
        out = self.verify("c64", "-o", str(self.root / "v.json"))[1]
        self.assertIn("1 good", out)
        self.assertIn("the list does not have Turrican (USA) (Side 1).nib", (self.root / "v.json").read_text())
        for n, first in (("Turrican (USA)", "Other (USA) (Side 1).nib"), ("Turrican (USA)", "readme.nib"),
                         ("Elite (USA)", "Elite (USA) (Side 1).nib")):  # another game, no side, or on the list but different
            disk(n, (first, b"changed" * 200), ("Turrican (USA) (Side 2).nib", self.other))
            self.assertIn("1 unknown", self.verify("c64", "--again", "--title", n.split(" (")[0])[1], first)

    def cso(self, data, block=2048):
        packed, index = [], []
        at = 24 + 4 * (len(data) // block + 1)
        for i in range(0, len(data), block):
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            raw = data[i:i + block]
            small = c.compress(raw) + c.flush()
            plain = i == 0
            index.append(at | (1 << 31 if plain else 0))
            packed.append(raw if plain else small)
            at += len(packed[-1])
        index.append(at)
        return b"CISO" + bytes(4) + len(data).to_bytes(8, "little") + block.to_bytes(4, "little") + b"\x01\0\0\0" + \
            b"".join(x.to_bytes(4, "little") for x in index) + b"".join(packed)

    def test_cso(self):
        disc = b"psp" * 2048 + bytes(2048)
        self.dat("psp", ("Lumines (USA).iso", disc))
        whole = self.cso(disc)
        self.put(self.src, "Lumines (USA).cso", whole)
        self.assertIn("1 good", self.verify("psp")[1])
        for bad in ((b"none" + whole[4:], whole[:8] + bytes(8) + whole[16:], whole[:30],
                                 whole[:-20] + b"\xff" * 20)):
            self.put(self.src, "Lumines (USA).cso", bad)
            self.assertRegex(self.verify("psp", "--again")[1], "1 (broken|unknown)")
        self.put(self.src, "Lumines (USA).cso", whole[:40] + b"\xff" * 8 + whole[48:])
        self.assertNotIn("1 good", self.verify("psp", "--again")[1])

    def test_7z(self):
        self.dat("snes", ("Chrono Trigger (USA).sfc", self.good))
        self.put(self.src, "Chrono Trigger (USA).7z")
        listing = f"Path = a.sfc\nSize = 3072\nCRC = {zlib.crc32(self.good):08X}\n\nPath = folder\nSize = 0\n"
        with mock.patch.object(tools.shutil, "which", return_value=None):
            out = self.verify("snes")[1]
            self.assertIn("1 not checked", out)
            self.assertIn("needs 7z, which is not installed", out)
        with mock.patch.object(tools.shutil, "which", return_value="/bin/7z"), \
                mock.patch.object(tools, "run", return_value=listing) as r:
            self.assertIn("1 good", self.verify("snes", "--quick")[1])
            self.assertEqual(r.call_count, 1)
            self.assertIn("1 good", self.verify("snes")[1])
            self.assertEqual(r.call_count, 3)
        with mock.patch.object(tools.shutil, "which", return_value="/bin/7z"), \
                mock.patch.object(tools, "run", side_effect=OSError("7z: Data Error")):
            self.assertIn("Data Error", self.verify("snes", "--again")[1])

    def test_disc_forms(self):
        self.dat("psx", ("Tekken 3 (USA).bin", self.good))
        self.put(self.src, "Tekken 3 (USA).chd")
        self.put(self.src, "Klonoa (USA).pbp")
        with mock.patch.object(tools.shutil, "which", return_value=None):
            out = self.verify("psx")[1]
            self.assertIn("needs chdman", out)
            self.assertIn("no official checksums for pbp files", out)
        with mock.patch.object(tools.shutil, "which", return_value="/bin/x"):
            with mock.patch.object(tools, "run", return_value="ok"):
                self.assertIn("quick does not read chd files", self.verify("psx", "--quick")[1])
                self.assertIn("1 intact", self.verify("psx")[1])
            with mock.patch.object(tools, "run", side_effect=OSError("chdman hangs on it")):
                self.assertIn("chdman hangs on it", self.verify("psx", "--again")[1])

    def test_dolphin_forms(self):
        self.dat("gamecube", ("Ikaruga (USA).iso", self.good))
        self.put(self.src, "Ikaruga (USA).rvz")
        with mock.patch.object(tools.shutil, "which", return_value=None):
            self.assertIn("needs dolphin-tool", self.verify("gamecube")[1])
        with mock.patch.object(tools.shutil, "which", return_value="/bin/x"):
            self.assertIn("quick does not read disc images", self.verify("gamecube", "--quick")[1])
            for answer, want in ((f"{zlib.crc32(self.good):08x}\n", "1 good"), ("", "cannot read it"),
                                 (OSError("dolphin-tool: bad"), "dolphin-tool: bad")):
                with mock.patch.object(tools, "run", side_effect=[answer]):
                    self.assertIn(want, self.verify("gamecube", "--again")[1])

    def test_without_checksums(self):
        self.assertRegex(self.verify("snes")[1], "verify --download")
        s = next((n for n, x in SYSTEMS.items() if not x.dats and "verify" in cli.commands_of(x)), None)
        if s:
            self.zip("a.zip", "a.rom", b"x")
            self.assertIn("no official checksums for", self.verify(s)[1])

    def test_download(self):
        self.put(self.src, "Chrono Trigger (USA).sfc", self.good)
        text = f'game (\n rom ( name "Chrono Trigger (USA).sfc" size 3072 crc {zlib.crc32(self.good):08X} )\n)'.encode()
        with mock.patch.object(verify.urllib.request, "urlopen", side_effect=lambda *a, **k: io.BytesIO(text)) as web:
            self.assertIn("1 good", self.verify("snes", "--download")[1])
            self.assertTrue(web.call_args[0][0].startswith("https://raw.githubusercontent.com/libretro/"))
        with mock.patch.object(verify.urllib.request, "urlopen", side_effect=lambda *a, **k: io.BytesIO(b"<html>")):
            self.assertIn("no checksums in", self.verify("snes", "--download")[1])
        with mock.patch.object(verify.urllib.request, "urlopen", side_effect=AssertionError):
            self.assertIn("1 good", self.verify("snes")[1])  # never online without --download

    def test_progress(self):
        self.dat("snes", ("Chrono Trigger (USA).sfc", self.good))
        self.put(self.src, "Chrono Trigger (USA).sfc", self.good)
        with mock.patch.object(cli.time, "monotonic", side_effect=range(0, 9000, 30)):
            self.assertIn("1 of 1 checked", self.verify("snes")[1])


FAKE = {
    # Only what the tests need. The real programs are tried by hand.
    "chdman": """import sys, os
a = sys.argv
i = a[a.index("-i") + 1]
if any(b"bad" in open(os.path.join(os.path.dirname(i), n), "rb").read() for n in os.listdir(os.path.dirname(i))
       if n.endswith(".bin")): sys.exit("Error: input is damaged")
if a[1] != "verify": open(a[a.index("-o") + 1], "wb").write(a[1].encode())
""",
    "dolphin-tool": """import sys, hashlib
a = sys.argv
i = a[a.index("-i") + 1]
d = open(i, "rb").read()
if a[1] == "convert": open(a[a.index("-o") + 1], "wb").write(d if d[:3] != b"odd" else b"other")
else: print(hashlib.sha1(d).hexdigest())
""",
    "7z": """import sys, os
folder = next(x[2:] for x in sys.argv if x.startswith("-o"))
open(os.path.join(folder, "disc.iso"), "wb").write(b"disc")
""",
}


class Convert(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for n, code in FAKE.items():
            p = self.bin / n
            p.write_text(f"#!{sys.executable}\n{code}")
            p.chmod(0o755)
        p = mock.patch.dict(os.environ, {"PATH": str(self.bin)})
        p.start()
        self.addCleanup(p.stop)

    def convert(self, system, *args):
        return run(cli.main, system, ["convert", "--src", str(self.src), "--to-delete", str(self.root / "old"), *args])

    def cue(self, name, data=b"disc"):
        self.put(self.src, f"{name}/{name}.bin", data)
        return self.put(self.src, f"{name}/{name}.cue", f'FILE "{name}.bin" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n'.encode())

    def test_chd_and_back(self):
        self.cue("Tekken 3 (USA)")
        with zipfile.ZipFile(self.src / "Klonoa (USA).zip", "w") as z:
            z.writestr("disc.iso", b"disc")
        self.put(self.src, "Ridge Racer (USA).7z")
        self.put(self.src, "Wipeout (USA).chd")
        before = self.names(self.src)
        out = self.convert("psx")[1]
        self.assertIn("1 games are chd already, 3 to convert", out)
        self.assertEqual(self.names(self.src), before)
        code, out = self.convert("psx", "--apply", "-o", str(self.root / "c.txt"))
        self.assertEqual(code, 0, out)
        self.assertIn("3 converted, 0 failed", out)
        self.assertEqual(self.names(self.src), ["Klonoa (USA).chd", "Ridge Racer (USA).chd",
                                                "Tekken 3 (USA)/Tekken 3 (USA).chd", "Wipeout (USA).chd"])
        self.assertIn("converted: Klonoa", (self.root / "c.txt").read_text())
        self.assertIn("0 to convert", self.convert("psx")[1])
        log = next((cli.ROOT / "logs").glob("convert_*")).stem
        self.assertEqual(run(cli.main, "psx", ["revert", log, "--apply"])[0], 0)
        self.assertEqual(self.names(self.src), before)

    def test_choose_games(self):
        self.cue("Tekken 3 (USA)")
        self.cue("My Own Game (USA)")
        for args in (("--title", "Tekken 3"), ("--top", "100")):
            self.assertIn("1 to convert", self.convert("psx", *args)[1])

    def test_failure_keeps_the_originals(self):
        self.cue("Tekken 3 (USA)", b"bad")
        with zipfile.ZipFile(self.src / "Two (USA).zip", "w") as z:
            z.writestr("a.iso", b"disc")
            z.writestr("b.iso", b"disc")
        with zipfile.ZipFile(self.src / "None (USA).zip", "w") as z:
            z.writestr("a.txt", b"disc")
        self.put(self.src, "Damaged (USA).zip", b"no zip")
        before = self.names(self.src)
        code, out = self.convert("psx", "--apply")
        self.assertEqual(code, 1)
        for text in ("input is damaged", "2 discs inside", "no disc image in it", "cannot unpack it", "0 converted, 4 failed"):
            self.assertIn(text, out)
        self.assertEqual(self.names(self.src), before)

    def test_failed_move_puts_everything_back(self):
        self.cue("Tekken 3 (USA)")
        before, real, n = self.names(self.src), Path.rename, []

        def rename(path, target):
            n.append(target)
            if len(n) == 3:
                raise OSError("disk")
            return real(path, target)
        with mock.patch.object(Path, "rename", rename):
            self.assertIn("failed: disk", self.convert("psx", "--apply")[1])
        self.assertEqual(self.names(self.src), before)

    def test_original_name_is_taken(self):
        self.cue("Tekken 3 (USA)")
        self.put(self.root / "old", f"psx/Tekken 3 (USA)/Tekken 3 (USA).bin")
        before = self.names(self.src)
        self.assertIn("already exists", self.convert("psx", "--apply")[1])
        self.assertEqual(self.names(self.src), before)

    def test_rvz(self):
        for name, data in (("Ikaruga (USA).iso", b"disc"), ("Odd (USA).iso", b"odd"), ("Small (USA).nkit.iso", b"disc")):
            self.put(self.src, name, data)
        out = self.convert("gamecube", "--apply")[1]
        self.assertIn("1 converted, 1 failed", out)
        self.assertIn("not the same as the original", out)
        self.assertEqual(self.names(self.src), ["Ikaruga (USA).rvz", "Odd (USA).iso", "Small (USA).nkit.iso"])

    def test_what_is_skipped(self):
        self.cue("Tekken 3 (USA)")
        (self.src / "Tekken 3 (USA)/Tekken 3 (USA).bin").unlink()
        self.put(self.src, "Klonoa (USA).iso")
        self.put(self.src, "Klonoa (USA).chd")
        self.put(self.src, "Wipeout (USA).pbp")
        out = self.convert("psx")[1]
        for text in ("file that belongs to it is missing", "there is a chd already", "cannot convert pbp files", "0 to convert"):
            self.assertIn(text, out)

    def test_dvd_or_cd(self):
        iso = self.put(self.src, "Ico (USA).iso", b"disc")
        self.convert("ps2", "--apply")
        self.assertEqual((self.src / "Ico (USA).chd").read_bytes(), b"createcd")
        (self.src / "Ico (USA).chd").unlink()
        shutil.rmtree(self.root / "old")
        iso.write_bytes(b"disc")
        with mock.patch.object(convert, "CD_SIZE", 2):
            self.convert("ps2", "--apply")
        self.assertEqual((self.src / "Ico (USA).chd").read_bytes(), b"createdvd")

    def test_missing_program(self):
        self.cue("Tekken 3 (USA)")
        before = self.names(self.src)
        (self.bin / "chdman").unlink()
        self.assertIn("brew install rom-tools", self.convert("psx")[1])
        self.assertIn("nothing was converted", self.convert("psx", "--apply")[1])
        self.assertEqual(self.names(self.src), before)
        self.assertIn("no games found", run(cli.main, "psx", ["convert", "--src", str(self.dst)])[1])

    def test_program_that_hangs_or_fails(self):
        (self.bin / "chdman").write_text(f"#!{sys.executable}\nimport time\nprint('x', flush=True)\ntime.sleep(60)\n")
        start = time.monotonic()
        with mock.patch.object(tools, "PATIENCE", 0.2), self.assertRaisesRegex(OSError, "hangs"):
            tools.run("chdman", "verify")
        self.assertLess(time.monotonic() - start, 20)
        (self.bin / "chdman").write_text(f"#!{sys.executable}\nimport sys\nsys.exit(3)\n")
        with self.assertRaisesRegex(OSError, "no message"):
            tools.run("chdman", "verify")


class Context(AllSystems):
    """Commands and help only have what makes sense for the chosen systems."""
    def test_commands_per_system(self):
        want = {"convert": {"psx", "saturn", "segacd", "dreamcast", "ps2", "pcenginecd", "gamecube", "wii"}, "pack": {"dos"}}
        for command, systems in want.items():
            self.assertEqual({n for n, s in SYSTEMS.items() if command in cli.commands_of(s)}, systems)
        for s in SYSTEMS.values():
            self.assertFalse(s.zip and s.convert, s.name)

    def test_every_reason(self):
        for s in SYSTEMS.values():
            for command in cli.COMMANDS:
                if command not in cli.commands_of(s):
                    code, out = run(cli.main, s.name, [command])
                    self.assertTrue(code)
                    self.assertIn(f"{command} is not for {s.title}: ", out)


class Help(AllSystems):
    """--help says what is possible at the place in the command line where it is."""
    def setUp(self):
        super().setUp()
        self.script = romtop_script()
        known, real = {}, guide.games_of
        self.real_games = real
        # reading the long lists again for each help text takes minutes

        def games(system):
            if system.name not in known:
                known[system.name] = real(system)
            return known[system.name]
        self.games = self.patch(guide, "games_of", side_effect=games)

    def all(self, *args):
        return run(lambda: sys.exit(self.script.run(list(args))))

    def help(self, line):
        code, out = self.all(*shlex.split(line))
        self.assertEqual(code, 0, f"{line}\n{out}")
        self.assertTrue(out.strip(), line)
        return out

    def lines(self, out):
        """The commands in a help text that can be used as they are."""
        for x in out.split("\n"):
            if x.startswith("  python3 romtop.py") and "[" not in x and not re.search(r" [A-Z:]{3,}( |$)", x):
                yield x.split("romtop.py", 1)[1].replace("~", "/tmp")

    @staticmethod
    def kind(system):
        """Systems with the same kind have the same commands and options."""
        return (system.discs, system.zip, system.packed, system.codes, system.browser, system.retroarch,
                system.convert, bool(system.dats), system.ids)

    def check_line(self, line):
        """Every example has to be a command that the tool accepts, for each of its systems."""
        words = shlex.split(line)
        chosen, start, rest, waiting = self.script.choose(words)
        if guide.asked(words):
            return self.help(line)
        self.assertIsNone(waiting)
        if rest[0] in guide.WORDS:
            return self.assertEqual(rest[1:], [], line)
        kinds = {self.kind(SYSTEMS[n]): n for n in chosen}  # one system of each kind is enough
        chosen = list(kinds.values())
        fits = guide.fit(rest, chosen)[0]
        for n in chosen:
            if n in fits and not (rest[0] == "config" and not start):
                p = cli.parser(SYSTEMS[n], cli.settings(SYSTEMS[n]))
                code, out = run(lambda: self.assertEqual(p.parse_known_args(fits[n])[1], [], line))
                self.assertEqual(code, 0, f"{line}\n{out}")
        return None

    def test_every_place(self):
        """All systems, commands, actions and options: the help works and is about that option."""
        seen = set()
        for n, system in SYSTEMS.items():
            out = self.help(f"--system {n} --help")
            tree = guide.subs(cli.parser(system, cli.settings(system)))
            for command in cli.COMMANDS:
                self.assertEqual(bool(re.search(rf"(?m)^  {command} ", out)), command in cli.commands_of(system), (n, command))
            kind = self.kind(system)
            for command, (p, _) in tree.items():
                for name, q in [(command, p), *((f"{command} {a}", x) for a, (x, _) in guide.subs(p).items())]:
                    out = self.help(f"{name} --system {n} --help")
                    self.assertIn(f"System: {system.title}", out)
                    options = guide.options_of(q)
                    shown = set(re.findall(r"(?m)^  (?:-\w, )?(--[a-z-]+)", out))
                    self.assertEqual(shown, set(options), (n, name))
                    if kind in seen:
                        continue
                    for line in self.lines(out):
                        self.check_line(line)
                    for flag, act in options.items():
                        if guide.takes_value(act):
                            out = self.help(f"--system {n} {name} {flag} --help")
                            self.assertIn(flag, out.split("\n")[0])
                            for c in act.choices or ():
                                self.assertRegex(out, rf"(?m)^  {c} +\w")
                            for line in self.lines(out):
                                self.check_line(line)
            seen.add(kind)

    def test_order_makes_no_difference(self):
        want = self.help("--system c64 copy --help")
        for line in ("copy --system c64 --help", "copy --system=c64 -h", "copy --help --system c64", "--help copy -s c64",
                     "-h --system c64 copy", "help copy --system c64", "--system c64 help copy", "-s c64 copy --hel"):
            self.assertEqual(self.help(line), want, line)
        want = self.help("-s snes favorites add --help")
        for line in ("favorites -s snes add --help", "favorites add -s snes --help", "favorites --help add -s snes",
                     "help favorites add -s snes"):
            self.assertEqual(self.help(line), want, line)

    def test_the_main_help(self):
        want = self.help("--help")
        for line in ("", "-h", "help"):
            self.assertEqual(self.help(line), want)
        for command in cli.COMMANDS:
            self.assertRegex(want, rf"(?m)^  {command} ")
        self.assertIn("as chd or rvz files", want)
        for line in self.lines(want):
            self.check_line(line)
        self.assertEqual(self.help("--system c64"), self.help("--system c64 --help"))
        self.assertEqual(self.help("favorites"), self.help("favorites --help"))
        self.assertEqual(self.help("-s nes favorites"), self.help("-s nes favorites --help"))

    def test_every_command_for_all_systems(self):
        trees = {n: guide.subs(cli.parser(s, cli.settings(s))) for n, s in SYSTEMS.items()}
        for chosen in (list(SYSTEMS), ["nes", "psx"], ["dos", "gamecube", "switch"]):
            start = "" if len(chosen) > 3 else f"--system {','.join(chosen)} "
            for command in cli.COMMANDS:
                able = [n for n in chosen if command in trees[n]]
                if not able:
                    continue
                out = self.help(f"{start}{command} --help")
                every = {f for n in able for f in guide.options_of(trees[n][command][0])}
                shown = set(re.findall(r"(?m)^  (?:-\w, )?(--[a-z-]+)", out))
                self.assertEqual(shown, every - set(cli.ONE_SYSTEM), (start, command))
                for f in every & set(cli.ONE_SYSTEM):
                    self.assertRegex(out, rf"(?s)With one system.*{f}")
                for line in self.lines(out):
                    self.check_line(line)
        out = self.help("copy --help")
        self.assertRegex(out, r"(?s)--incomplete\n.*?only for: gamecube, wii, psx")
        self.assertRegex(out, r"(?s)--prefer REGIONS\n.*?not for: neogeo, arcade, dos")
        self.assertIn("<system>_<command>.txt", out)
        self.assertNotIn("c64_copy", out)
        self.assertIn("as chd or rvz files", self.help("convert --help"))
        self.assertIn("as rvz files", self.help("convert -s wii,gamecube --help"))
        self.assertIn("Not for: nes", self.help("convert -s nes,psx --help"))
        self.assertIn("python3 romtop.py --skip nes copy", self.help("copy --skip nes --help"))

    def test_what_is_given_already(self):
        out = self.help("copy --system c64 --top 50 --prefer=europe,usa --help")
        self.assertIn("In your command already:\n  --top 50 --prefer europe,usa\n", out)
        self.assertIn("python3 romtop.py --system c64 copy --top 50 --prefer europe,usa [options]", out)
        self.assertNotRegex(out, r"(?m)^  --(top|prefer) [A-Z]")
        self.assertRegex(out, r"(?m)^  --title NAME")
        out = self.help("remove -s snes --title 'Shaq Fu' --help")
        self.assertRegex(out, r"(?m)^  --title NAME")  # can be repeated
        self.assertIn("remove --title 'Shaq Fu' [options]", out)
        self.assertIn("remove --title NAME [options]", self.help("remove -s snes --help"))
        self.assertIn("preview until you add --apply", self.help("copy --help"))
        self.assertNotIn("preview until", self.help("copy --apply --help"))
        self.assertIn("  --top 50\n", self.help("copy --to 50 --help"))  # the beginning of an option

    def test_values(self):
        out = self.help("--system --help")
        for n, s in SYSTEMS.items():
            self.assertRegex(out, rf"(?m)^  {n} +{re.escape(s.title)}$")
        self.assertEqual(self.help("-s --help"), out)
        self.assertEqual(self.help("--system= --help"), out)
        out = self.help("convert --system --help")
        self.assertIn("psx", out)
        self.assertNotIn("snes", out)
        self.assertIn("all systems except these", self.help("copy --skip --help").lower())
        self.assertIn("The list of Commodore 64 has 2,6", self.help("copy -s c64 --top --help"))
        self.assertIn("scandinavia", self.help("copy --prefer --help"))
        self.assertIn("only for: dos", self.help("copy --removed --help").lower())
        self.assertIn("required", self.help("remove -s snes --title --help"))
        out = self.help("config set --target --help")
        self.assertNotIn("dosbox", out)
        for line in self.lines(self.help("config --help") + self.help("config set --help")):
            self.check_line(line)
        self.assertNotIn("--src", self.help("config set --help"))
        self.assertIn("--src", self.help("config -s snes set --help"))
        # only the option before --help is meant
        self.assertIn("Copy games", self.help("copy --help --apply"))

    def test_mistakes_in_a_line_with_help(self):
        for line, text in (("-s snes copy --incomplete --help", "--incomplete is not for Super Nintendo. copy has it for: gamecube"),
                           ("-s snes copy --quick --help", "It is an option of: verify"),
                           ("-s snes copy --aply --help", "Did you mean --apply?"),
                           ("-s snes copy --nonsense --help", "copy has no --nonsense"),
                           ("-s snes copy --target ps2 --help", "--target cannot be ps2. It can be: romm, all"),
                           ("-s snes copy --top many --help", "--top cannot be many"),
                           ("-s snes copy --max-gb much --help", "--max-gb cannot be much"),
                           ("-s snes copy --top --apply --help", "--top needs a value"),
                           ("-s snes copy Donkey Kong --help", "Names with spaces need quotes"),
                           ("-s snes copy -- --help x --help", None),
                           ("copy --src /x --help", "--src is for one system"),
                           ("--top 5 copy --help", "Give the command first"),
                           ("--target --help", "--target is an option of: copy, sync"),
                           ("--tarquet --help", "unknown option: --tarquet. Did you mean --target?"),
                           ("systems --apply --help", "systems takes no --apply"),
                           ("favorites add --quick -s snes --help", "favorites add has no --quick")):
            if text:
                self.assertIn(text, " ".join(self.help(line).split()), line)
        for line, text in (("coppy --help", "unknown command: coppy. Did you mean copy?"),
                           ("-s snes convert --help", "convert is not for Super Nintendo: these games"),
                           ("-s neogeo,arcade zip --help", "zip is not for Neo Geo"),
                           ("favorites ad --help", "unknown action: ad. Did you mean add?"),
                           ("-s snse --help", "Did you mean snes?")):
            code, out = self.all(*shlex.split(line))
            self.assertTrue(code, line)
            self.assertIn(text, out)

    def test_words_that_look_like_help(self):
        self.put(self.collection, "Nintendo/SNES/Help (USA).sfc")
        self.assertIn("Help (USA)", self.all("-s", "snes", "search", "help")[1])
        self.assertIn("not found", self.all("-s", "snes", "copy", "--title", "help me")[1])

    def test_errors_without_help(self):
        """A mistake gives one short text with the place of the help, and nothing runs."""
        for line, text, where in (
                ("coppy", "unknown command: coppy. Did you mean copy?", "romtop.py --help"),
                ("-s snes coppy", "Did you mean copy?", "--system snes --help"),
                ("-s snes copy --incomplete --apply", "--incomplete is not for Super Nintendo", "--system snes copy --help"),
                ("-s snes,nes copy --incomplete --apply", "--incomplete is not for", "--system snes,nes copy --help"),
                ("-s snes copy --aply", "Did you mean --apply?", "--system snes copy --help"),
                ("-s snes copy --title Donkey Kong --apply", "Kong does not belong here", "--system snes copy --help"),
                ("-s snes copy --top", "expected one argument", "--system snes copy --help"),
                ("-s snes remove", "--title", "--system snes remove --help"),
                ("copy --tpo 5", "Did you mean --top?", "romtop.py copy --help"),
                ("-s snes favorites ad x", "unknown action: ad. Did you mean add?", "--system snes favorites --help"),
                ("-s snes favorites add x --quick", "favorites add has no --quick", "favorites add --help"),
                ("--top 5 copy", "Give the command first", "romtop.py --help"),
                ("systems now", "takes no now", "--system"),
                ("config set --src x", "Choose one with --system", "config --help"),
                ("config set --nonsense x", "unrecognized", "config --help")):
            code, out = self.all(*shlex.split(line))
            self.assertTrue(code, line)
            self.assertIn(text, out, line)
            self.assertIn(where, out, line)
            self.assertLess(len(out.split("\n")), 9, out)
        self.assertEqual(self.names(self.romm), [])

    def test_option_that_not_every_system_has(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.put(self.collection, "Arcade/Neo Geo/Games/mslug.zip")
        self.put(self.collection, "Sony/PlayStation/Games/USA/Metroid (USA).chd")
        code, out = self.all("-s", "neogeo,nes", "copy", "--prefer", "europe,usa", "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("Without --prefer, because it does nothing there: neogeo", out)
        self.assertIn("nes/Metroid (USA).nes", self.names(self.romm))
        for args in (("--incomplete",), ("--pref=usa",), ("-o", "json"), ("-ojson",), ("--title", "Metroid", "--")):
            self.assertIn("2 of 2 systems done", self.all("-s", "nes,psx", "copy", *args)[1], args)
        self.assertTrue((self.root / "psx_copy.json").is_file())
        self.assertIn("systems done", self.all("-s", "nes,dos", "copy", "--for", "romm")[1])
        code, out = self.all("-s", "nes,snes", "copy", "--apply", "--nonsense")
        self.assertEqual(code, 2)
        self.assertNotIn("===", out)  # nothing ran

    def test_help_changes_nothing(self):
        before = self.names(self.root)
        for line in ("copy --apply --help", "sync --apply -h", "-s snes favorites add Metroid --help", "systems --help",
                     "config set --prefer japan --help", "-s snes organize --apply --help", "logs --help", "options --help"):
            self.help(line)
        self.assertEqual(self.names(self.root), before)

    def test_works_when_the_settings_do_not(self):
        shutil.rmtree(self.collection)
        for text in ("nonsense", "[DEFAULT]\ntarget = ps2\n", "[collection folders]\nwrong = x\n", "[DEFAULT]\na = 1\na = 2\n"):
            (self.root / "config.ini").write_text(text)
            for line in ("--help", "copy --help", "-s snes copy --target --help", "config set --help", "-s snes config --help",
                         "options"):
                self.help(line)
        shutil.rmtree(self.root / "lists")
        self.assertEqual(self.real_games(SYSTEMS["nes"]), [])  # no list, and no error
        self.help("-s snes copy --help")
        self.help("-s snes copy --top --help")

    def test_logs(self):
        self.assertIn("There are no logs yet", self.help("revert --help"))
        for i in range(1, 8):
            self.put(self.root / "logs", f"organize_snes_2026010{i}_120000.jsonl", b"")
        self.put(self.root / "logs", "zip_nes_20260201_120000.jsonl", b"")
        self.put(self.root / "logs", "other.jsonl", b"")
        out = self.help("revert --help")
        self.assertIn("romtop.py revert zip_nes_20260201_120000 --apply", out)
        self.assertIn("organize_snes_20260104", out)
        self.assertNotIn("organize_snes_20260103", out)
        self.assertNotIn("zip_nes", self.help("-s snes logs --help"))
        out = self.help("revert organize_snes_20260101_120000 --help")
        self.assertIn("System: Super Nintendo", out)
        self.assertIn("revert organize_snes_20260101_120000 [options]", out)

    def test_every_option(self):
        out = self.help("options")
        for n, s in SYSTEMS.items():
            for command, (p, _) in guide.subs(cli.parser(s, cli.settings(s))).items():
                for q in (p, *(x for x, _ in guide.subs(p).values())):
                    for flag in guide.options_of(q):
                        self.assertRegex(out, rf"(?m)^  (-\w, )?{flag}\b")
        out = self.help("-s snes options")
        self.assertNotIn("--incomplete", out)
        self.assertIn("--src", out)
        self.assertIn("--anyway", out)

    def test_narrow_and_wide_screens(self):
        for size in ("20", "60", "80", "300"):
            with mock.patch.dict(os.environ, {"COLUMNS": size}):
                for line in ("--help", "copy --help", "copy --target --help", "options", "--system --help"):
                    long = [x for x in self.help(line).split("\n") if len(x) > 100 and "python3" not in x]
                    self.assertEqual(long, [], (size, line))

    def test_real_process(self):
        for args, text in ((["copy", "--system", "c64", "--help"], "System: Commodore 64"), ([], "Fill RomM")):
            done = subprocess.run([sys.executable, "-B", str(ROOT / "romtop.py"), *args], capture_output=True, text=True,
                                  cwd=self.root)
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            self.assertIn(text, done.stdout)
        done = subprocess.run([sys.executable, "-B", str(ROOT / "romtop.py"), "copy", "--aply"], capture_output=True,
                              text=True, cwd=self.root)
        self.assertEqual(done.returncode, 2)
        self.assertIn("Did you mean --apply?", done.stderr)


class Script(AllSystems):
    """romtop.py as you start it."""
    def start(self, *args, run_=None):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["romtop.py", *args]), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as e:
            runpy.run_path(str(ROOT / "romtop.py"), run_name="__main__")
        return e.exception.code, out.getvalue()

    def test_start(self):
        code, out = self.start()
        self.assertEqual(code, 0)
        self.assertIn("Usage:\n  python3 romtop.py", out)
        self.assertEqual(self.start("--system", "nes", "copy")[0], 0)

    def test_stop_and_closed_pipe(self):
        with mock.patch.object(guide, "show", side_effect=KeyboardInterrupt):
            self.assertEqual(self.start("-h")[0], "\nStopped.")
        with mock.patch.object(cli, "main", side_effect=SystemExit("\nStopped.")):
            self.assertEqual(self.start("list")[0], 1)  # the other systems do not start any more
        with mock.patch.object(guide, "show", side_effect=BrokenPipeError), \
                mock.patch.object(sys, "argv", ["romtop.py", "-h"]), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            runpy.run_path(str(ROOT / "romtop.py"), run_name="__main__")  # ends without an error

    def test_real_process(self):
        done = subprocess.run([sys.executable, "-B", str(ROOT / "romtop.py"), "--system", "ness", "copy"],
                              capture_output=True, text=True, cwd=self.root)
        self.assertEqual(done.returncode, 1)
        self.assertIn("Did you mean", done.stderr)

    def test_favorites_of_all_systems(self):
        self.assertIn("No favorites yet", self.all("favorites", "list")[1])
        self.assertIn("No favorites yet", self.all("--system", "nes", "favorites", "list")[1])
        self.all("--system", "snes", "favorites", "add", "Super Metroid")
        out = self.all("favorites", "list")[1]
        self.assertIn("=== Super Nintendo ===\nSuper Metroid", out)
        self.assertNotIn("Game Boy", out)

    def test_one_system_that_fails(self):
        code, out = self.all("--system", "gba,nes", "missing")
        self.assertEqual(code, 1)
        self.assertIn("no folder for Game Boy Advance", out)
        self.assertIn("1 of 2 systems done", out)
        self.assertIn("Not finished: gba", out)

    def test_systems_without_access(self):
        with mock.patch.object(cli, "find_src", side_effect=PermissionError):
            self.assertRegex(self.all("systems")[1], r"(?m)^nes .* no access +no +yes$")

    def test_empty_names(self):
        self.assertIn("one or more names", self.all("--system", ",", "copy")[1])


if __name__ == "__main__":
    unittest.main()
