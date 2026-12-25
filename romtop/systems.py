"""The systems and the files they use. The names of their folders are in folders.ini."""
from dataclasses import dataclass, replace
from typing import Tuple

ARCHIVES = (".zip", ".7z")


@dataclass(frozen=True)
class System:
    name: str                    # shown to the user, also the name of the list file
    title: str
    maker: str                   # manufacturer folder in the collection
    formats: Tuple[str, ...]     # best format first
    discs: bool = False
    zip: bool = False            # cartridge games, which every emulator can read from a zip
    packed: bool = False         # DOS: a game is a folder or a zip, and has to be packed for RomM
    codes: bool = False          # arcade: files have a short code as name, such as mslug.zip, and no region
    browser: bool = True         # RomM can play it in the browser: _EJS_CORES_MAP in the source of RomM 5.4
    retroarch: bool = True       # RetroArch has a core for it
    convert: str = ""            # disc images can become this smaller form, that emulators play directly
    dats: Tuple[str, ...] = ()   # lists of checksums in the libretro database, see verify.py
    ids: str = ""                # "disc": names like [RMCE01], "title": names like [0100000000010000]


CD = (".chd", ".pbp") + ARCHIVES + (".cue", ".ccd", ".iso", ".bin", ".img")

SYSTEMS = {s.name: s for s in (
    System("nes", "Nintendo Entertainment System", "Nintendo",
           (".nes", ".unf", ".unif") + ARCHIVES, zip=True),
    System("snes", "Super Nintendo", "Nintendo",
           (".sfc", ".smc") + ARCHIVES, zip=True),
    System("n64", "Nintendo 64", "Nintendo",
           (".z64", ".n64", ".v64") + ARCHIVES, zip=True),
    System("gamecube", "Nintendo GameCube", "Nintendo",
           (".rvz", ".ciso", ".gcz", ".iso", ".gcm") + ARCHIVES, True, browser=False, ids="disc", convert="rvz"),
    System("wii", "Nintendo Wii", "Nintendo",
           (".rvz", ".wbfs", ".wia", ".ciso", ".gcz", ".iso") + ARCHIVES, True, browser=False, ids="disc", convert="rvz"),
    System("wiiu", "Nintendo Wii U", "Nintendo",
           (".wua", ".wux", ".wud") + ARCHIVES, browser=False, retroarch=False, ids="title"),
    System("switch", "Nintendo Switch", "Nintendo",
           (".nsp", ".xci", ".nsz", ".xcz") + ARCHIVES, browser=False, retroarch=False, ids="title"),
    System("psx", "PlayStation", "Sony", CD, True, convert="chd"),
    System("ps2", "PlayStation 2", "Sony",
           (".chd", ".cso", ".iso") + ARCHIVES + (".cue", ".bin"), True, browser=False, convert="chd"),
    System("psp", "PlayStation Portable", "Sony",
           (".cso", ".iso", ".chd") + ARCHIVES + (".pbp",)),
    System("megadrive", "Sega Mega Drive / Genesis", "Sega",
           (".md", ".gen", ".bin", ".smd") + ARCHIVES, zip=True),
    System("mastersystem", "Sega Master System", "Sega",
           (".sms",) + ARCHIVES, zip=True),
    System("gamegear", "Sega Game Gear", "Sega",
           (".gg",) + ARCHIVES, zip=True),
    System("saturn", "Sega Saturn", "Sega", CD, True, convert="chd"),
    System("dreamcast", "Sega Dreamcast", "Sega",
           (".chd", ".gdi", ".cdi") + ARCHIVES + (".cue", ".iso", ".bin"), True, browser=False, convert="chd"),
    System("gb", "Game Boy", "Nintendo", (".gb",) + ARCHIVES, zip=True),
    System("gbc", "Game Boy Color", "Nintendo", (".gbc", ".gb") + ARCHIVES, zip=True),
    System("gba", "Game Boy Advance", "Nintendo", (".gba",) + ARCHIVES, zip=True),
    System("nds", "Nintendo DS", "Nintendo", (".nds",) + ARCHIVES, zip=True),
    System("virtualboy", "Virtual Boy", "Nintendo", (".vb", ".vboy") + ARCHIVES, zip=True),
    System("segacd", "Sega CD / Mega CD", "Sega", (".chd",) + ARCHIVES + (".cue", ".iso", ".bin"), True, convert="chd"),
    System("sega32x", "Sega 32X", "Sega", (".32x",) + ARCHIVES, zip=True),
    System("pcengine", "PC Engine / TurboGrafx 16", "NEC", (".pce",) + ARCHIVES, zip=True),
    System("atari2600", "Atari 2600", "Atari", (".a26", ".bin") + ARCHIVES, zip=True),
    System("atari7800", "Atari 7800", "Atari", (".a78", ".bin") + ARCHIVES, zip=True),
    System("lynx", "Atari Lynx", "Atari", (".lnx", ".lyx") + ARCHIVES, zip=True),
    System("colecovision", "ColecoVision", "Coleco", (".col", ".rom") + ARCHIVES, zip=True),
    System("ngpc", "Neo Geo Pocket Color", "SNK", (".ngc", ".ngp") + ARCHIVES, zip=True),
    System("fds", "Famicom Disk System", "Nintendo",
           (".fds", ".qd") + ARCHIVES, zip=True),
    System("ngp", "Neo Geo Pocket", "SNK",
           (".ngp",) + ARCHIVES, zip=True),
    System("wonderswan", "WonderSwan", "Bandai",
           (".ws",) + ARCHIVES, zip=True),
    System("wonderswancolor", "WonderSwan Color", "Bandai",
           (".wsc", ".ws") + ARCHIVES, zip=True),
    System("pcenginecd", "PC Engine CD / TurboGrafx CD", "NEC",
           (".chd",) + ARCHIVES + (".cue", ".iso", ".bin"), True, convert="chd"),
    System("supergrafx", "PC Engine SuperGrafx", "NEC",
           (".sgx", ".pce") + ARCHIVES, zip=True),
    System("atari5200", "Atari 5200", "Atari",
           (".a52", ".bin") + ARCHIVES, zip=True),
    System("jaguar", "Atari Jaguar", "Atari",
           (".j64", ".jag") + ARCHIVES, zip=True),
    System("c64", "Commodore 64", "Commodore",
           (".d64", ".g64", ".nib", ".crt", ".t64", ".tap", ".prg") + ARCHIVES, True, zip=True),
    System("vic20", "Commodore VIC 20", "Commodore",
           (".crt", ".prg", ".d64", ".a0", ".60", ".40", ".20") + ARCHIVES, zip=True),
    System("zxspectrum", "ZX Spectrum", "Sinclair",
           (".tzx", ".tap", ".z80", ".sna", ".dsk") + ARCHIVES, zip=True),
    System("cpc", "Amstrad CPC", "Amstrad",
           (".dsk", ".cdt", ".sna", ".cpr") + ARCHIVES, True, zip=True),
    System("neogeo", "Neo Geo", "Arcade", (".zip",), codes=True),
    System("arcade", "Arcade", "Arcade", (".zip",), codes=True),
    System("dos", "DOS", "PC", (".zip",), packed=True),
)}

DATS = {
    "nes": ("no-intro/Nintendo - Nintendo Entertainment System",),
    "snes": ("no-intro/Nintendo - Super Nintendo Entertainment System",),
    "n64": ("no-intro/Nintendo - Nintendo 64",),
    "gamecube": ("redump/Nintendo - GameCube",),
    "wii": ("redump/Nintendo - Wii",),
    "psx": ("redump/Sony - PlayStation",),
    "ps2": ("redump/Sony - PlayStation 2",),
    "psp": ("redump/Sony - PlayStation Portable", "no-intro/Sony - PlayStation Portable", "no-intro/Sony - PlayStation Portable (PSN)",),
    "megadrive": ("no-intro/Sega - Mega Drive - Genesis",),
    "mastersystem": ("no-intro/Sega - Master System - Mark III",),
    "gamegear": ("no-intro/Sega - Game Gear",),
    "saturn": ("redump/Sega - Saturn",),
    "dreamcast": ("redump/Sega - Dreamcast",),
    "gb": ("no-intro/Nintendo - Game Boy",),
    "gbc": ("no-intro/Nintendo - Game Boy Color",),
    "gba": ("no-intro/Nintendo - Game Boy Advance",),
    "nds": ("no-intro/Nintendo - Nintendo DS",),
    "virtualboy": ("no-intro/Nintendo - Virtual Boy",),
    "segacd": ("redump/Sega - Mega-CD - Sega CD",),
    "sega32x": ("no-intro/Sega - 32X",),
    "pcengine": ("no-intro/NEC - PC Engine - TurboGrafx 16",),
    "atari2600": ("no-intro/Atari - 2600",),
    "atari7800": ("no-intro/Atari - 7800",),
    "lynx": ("no-intro/Atari - Lynx",),
    "colecovision": ("no-intro/Coleco - ColecoVision",),
    "ngpc": ("no-intro/SNK - Neo Geo Pocket Color",),
    "fds": ("no-intro/Nintendo - Family Computer Disk System",),
    "ngp": ("no-intro/SNK - Neo Geo Pocket",),
    "wonderswan": ("no-intro/Bandai - WonderSwan",),
    "wonderswancolor": ("no-intro/Bandai - WonderSwan Color",),
    "pcenginecd": ("redump/NEC - PC Engine CD - TurboGrafx-CD",),
    "supergrafx": ("no-intro/NEC - PC Engine SuperGrafx",),
    "atari5200": ("no-intro/Atari - 5200",),
    "jaguar": ("no-intro/Atari - Jaguar",),
    "c64": ("no-intro/Commodore - 64",),
    "vic20": ("no-intro/Commodore - VIC-20",),
    "zxspectrum": ("no-intro/Sinclair - ZX Spectrum +3", "tosec/Sinclair - ZX Spectrum",),
    "cpc": ("tosec/Amstrad - CPC",),
}
SYSTEMS = {n: replace(s, dats=DATS.get(n, ())) for n, s in SYSTEMS.items()}
