"""The systems and the files they use. The names of their folders are in folders.ini."""
from dataclasses import dataclass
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
           (".rvz", ".ciso", ".gcz", ".iso", ".gcm") + ARCHIVES, True, ids="disc"),
    System("wii", "Nintendo Wii", "Nintendo",
           (".rvz", ".wbfs", ".wia", ".ciso", ".gcz", ".iso") + ARCHIVES, True, ids="disc"),
    System("wiiu", "Nintendo Wii U", "Nintendo",
           (".wua", ".wux", ".wud") + ARCHIVES, ids="title"),
    System("switch", "Nintendo Switch", "Nintendo",
           (".nsp", ".xci", ".nsz", ".xcz") + ARCHIVES, ids="title"),
    System("psx", "PlayStation", "Sony", CD, True),
    System("ps2", "PlayStation 2", "Sony",
           (".chd", ".cso", ".iso") + ARCHIVES + (".cue", ".bin"), True),
    System("psp", "PlayStation Portable", "Sony",
           (".cso", ".iso", ".chd") + ARCHIVES + (".pbp",)),
    System("megadrive", "Sega Mega Drive / Genesis", "Sega",
           (".md", ".gen", ".bin", ".smd") + ARCHIVES, zip=True),
    System("mastersystem", "Sega Master System", "Sega",
           (".sms",) + ARCHIVES, zip=True),
    System("gamegear", "Sega Game Gear", "Sega",
           (".gg",) + ARCHIVES, zip=True),
    System("saturn", "Sega Saturn", "Sega", CD, True),
    System("dreamcast", "Sega Dreamcast", "Sega",
           (".chd", ".gdi", ".cdi") + ARCHIVES + (".cue", ".iso", ".bin"), True),
    System("dos", "DOS", "PC", (".zip",), packed=True),
)}
