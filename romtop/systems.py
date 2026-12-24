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
    ids: str = ""                # "disc": names like [RMCE01], "title": names like [0100000000010000]


CD = (".chd", ".pbp") + ARCHIVES + (".cue", ".ccd", ".iso", ".bin", ".img")

SYSTEMS = {s.name: s for s in (
    System("nes", "Nintendo Entertainment System", "Nintendo",
           (".nes", ".unf", ".unif") + ARCHIVES),
    System("snes", "Super Nintendo", "Nintendo",
           (".sfc", ".smc") + ARCHIVES),
    System("n64", "Nintendo 64", "Nintendo",
           (".z64", ".n64", ".v64") + ARCHIVES),
    System("gamecube", "Nintendo GameCube", "Nintendo",
           (".rvz", ".ciso", ".gcz", ".iso", ".gcm") + ARCHIVES, True, "disc"),
    System("wii", "Nintendo Wii", "Nintendo",
           (".rvz", ".wbfs", ".wia", ".ciso", ".gcz", ".iso") + ARCHIVES, True, "disc"),
    System("wiiu", "Nintendo Wii U", "Nintendo",
           (".wua", ".wux", ".wud") + ARCHIVES, False, "title"),
    System("switch", "Nintendo Switch", "Nintendo",
           (".nsp", ".xci", ".nsz", ".xcz") + ARCHIVES, False, "title"),
    System("psx", "PlayStation", "Sony", CD, True),
    System("ps2", "PlayStation 2", "Sony",
           (".chd", ".cso", ".iso") + ARCHIVES + (".cue", ".bin"), True),
    System("psp", "PlayStation Portable", "Sony",
           (".cso", ".iso", ".chd") + ARCHIVES + (".pbp",)),
    System("megadrive", "Sega Mega Drive / Genesis", "Sega",
           (".md", ".gen", ".bin", ".smd") + ARCHIVES),
    System("mastersystem", "Sega Master System", "Sega",
           (".sms",) + ARCHIVES),
    System("gamegear", "Sega Game Gear", "Sega",
           (".gg",) + ARCHIVES),
    System("saturn", "Sega Saturn", "Sega", CD, True),
    System("dreamcast", "Sega Dreamcast", "Sega",
           (".chd", ".gdi", ".cdi") + ARCHIVES + (".cue", ".iso", ".bin"), True),
)}
