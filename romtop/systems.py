"""What each system is called on the NAS and in RomM, and which files it uses."""
from dataclasses import dataclass
from typing import Tuple

ARCHIVES = (".zip", ".7z")


@dataclass(frozen=True)
class System:
    name: str                    # shown to the user, also the name of the list file
    title: str
    maker: str                   # manufacturer folder in the collection
    nas: str                     # regular expression for the system folder on the NAS
    romm: Tuple[str, ...]        # RomM folder names, the default one first
    formats: Tuple[str, ...]     # best format first
    discs: bool = False
    ids: str = ""                # "disc": names like [RMCE01], "title": names like [0100000000010000]


CD = (".chd", ".pbp") + ARCHIVES + (".cue", ".ccd", ".iso", ".bin", ".img")

SYSTEMS = {s.name: s for s in (
    System("nes", "Nintendo Entertainment System", "Nintendo",
           r"^(nintendo entertainment system|nes)$", ("nes", "famicom"),
           (".nes", ".unf", ".unif") + ARCHIVES),
    System("snes", "Super Nintendo", "Nintendo",
           r"^(super nintendo|snes$)", ("snes", "sfam"),
           (".sfc", ".smc") + ARCHIVES),
    System("n64", "Nintendo 64", "Nintendo",
           r"^(nintendo 64|n64)$", ("n64",),
           (".z64", ".n64", ".v64") + ARCHIVES),
    System("gamecube", "Nintendo GameCube", "Nintendo",
           r"game ?cube", ("ngc", "gamecube", "gc"),
           (".rvz", ".ciso", ".gcz", ".iso", ".gcm") + ARCHIVES, True, "disc"),
    System("wii", "Nintendo Wii", "Nintendo",
           r"^(nintendo )?wii$", ("wii",),
           (".rvz", ".wbfs", ".wia", ".ciso", ".gcz", ".iso") + ARCHIVES, True, "disc"),
    System("wiiu", "Nintendo Wii U", "Nintendo",
           r"^(nintendo )?wii ?u$", ("wiiu",),
           (".wua", ".wux", ".wud") + ARCHIVES, False, "title"),
    System("switch", "Nintendo Switch", "Nintendo",
           r"^(nintendo )?switch$", ("switch",),
           (".nsp", ".xci", ".nsz", ".xcz") + ARCHIVES, False, "title"),
    System("psx", "PlayStation", "Sony",
           r"^(sony )?(playstation|playstation 1|ps1|psx)$", ("psx", "ps1", "ps"), CD, True),
    System("ps2", "PlayStation 2", "Sony",
           r"^(sony )?(playstation 2|ps2)$", ("ps2",),
           (".chd", ".cso", ".iso") + ARCHIVES + (".cue", ".bin"), True),
    System("psp", "PlayStation Portable", "Sony",
           r"portable|^psp$", ("psp",),
           (".cso", ".iso", ".chd") + ARCHIVES + (".pbp",)),
    System("megadrive", "Sega Mega Drive / Genesis", "Sega",
           r"mega ?drive|genesis", ("genesis", "megadrive", "genesis-slash-megadrive", "md"),
           (".md", ".gen", ".bin", ".smd") + ARCHIVES),
    System("mastersystem", "Sega Master System", "Sega",
           r"master ?system|mark iii", ("sms", "mastersystem"),
           (".sms",) + ARCHIVES),
    System("gamegear", "Sega Game Gear", "Sega",
           r"game ?gear", ("gamegear", "gg"),
           (".gg",) + ARCHIVES),
    System("saturn", "Sega Saturn", "Sega",
           r"saturn", ("saturn",), CD, True),
    System("dreamcast", "Sega Dreamcast", "Sega",
           r"dreamcast", ("dc", "dreamcast"),
           (".chd", ".gdi", ".cdi") + ARCHIVES + (".cue", ".iso", ".bin"), True),
)}
