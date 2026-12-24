# romcurator

Small tools that fill a RomM library with the best games of each system, and clear out the rest.

* **Previews first.** Nothing changes until you add `--apply`.
* **Never deletes.** Games you remove go to a holding folder, and `undo` puts them back.
* **Only reads the NAS.** The collection is never changed.
* **No installation.** You only need Python 3.8 or newer.

## Quick start

Run the scripts on the machine that has both the NAS collection and the RomM library. Set your folders first, see [Configuration](#configuration).

```bash
python3 snes.py --help                     # what the script can do
python3 snes.py copy --top 100             # preview copying the top 100
sudo python3 snes.py copy --top 100 --apply
sudo python3 snes.py copy --top 400 --apply
```

Scan the platform in RomM when a copy has finished, not while it runs.

## Systems

| Script | System | Games on the list | RomM folder |
|---|---|---|---|
| `nes.py` | Nintendo Entertainment System | 400 | `nes` |
| `snes.py` | Super Nintendo | 400 | `snes` |
| `n64.py` | Nintendo 64 | 319 | `n64` |
| `gamecube.py` | Nintendo GameCube | 400 | `ngc` |
| `psx.py` | PlayStation | 400 | `psx` |
| `ps2.py` | PlayStation 2 | 400 | `ps2` |
| `psp.py` | PlayStation Portable | 400 | `psp` |
| `megadrive.py` | Sega Mega Drive / Genesis | 400 | `genesis` |
| `mastersystem.py` | Sega Master System | 284 | `sms` |
| `gamegear.py` | Sega Game Gear | 283 | `gamegear` |
| `saturn.py` | Sega Saturn | 343 | `saturn` |
| `dreamcast.py` | Sega Dreamcast | 326 | `dc` |
| `dos.py` | DOS | packs games, no list | `dos` |

Some lists are shorter than 400 because the system does not have more English releases. For those, the list is close to the complete library.

## Commands

Every command has its own help, for example `python3 snes.py prune --help`.

### copy

Copies games from the list to RomM. It takes one version per game, skips what RomM already has, and keeps the discs of a game together.

| Option | What it does |
|---|---|
| `--apply` | Really copy |
| `--top N` | Use the first N games of the list |
| `--prefer usa,europe,japan` | Region order, best first |
| `--extra FILE` | Copy more titles, one per line in a text file |
| `--max-gb GB` | Choose at most this much |
| `--keep-free PERCENT` | Leave this part of the disk free |
| `--report FILE` | Write the result to a CSV file |

### prune

Moves out of RomM every game that is not on the list.

```bash
python3 psx.py prune --top 400               # preview
sudo python3 psx.py prune --top 400 --apply  # move them
```

* A game only moves if the NAS has it too. `--not-on-nas` turns that check off.
* To keep a game anyway, add its title to `keep/psx.txt`.
* The games go to the folder set as `removed`. The space is only free after you delete that folder yourself.

### undo

Puts the games that `prune` moved out back.

```bash
sudo python3 psx.py undo --apply
```

### list

Shows the ranked list and whether each game is in RomM, on the NAS or missing.

```bash
python3 n64.py list --top 100
```

## Configuration

Settings live in `config.ini`, next to the scripts. Create it from the example and edit it:

```bash
cp config.example.ini config.ini
```

`config.ini` is not stored in git, so your own paths stay on your machine.

Settings under `[DEFAULT]` apply to every system:

| Setting | What it is |
|---|---|
| `collection` | The collection on the NAS, with a folder per maker and system: `<collection>/<maker>/<system>/Games` |
| `romm` | The RomM library, with one folder per platform |
| `removed` | Where `prune` moves games to. It must be on the same disk as the RomM library, but outside it |
| `owner` | Owner of the copied files when a script runs with `sudo`, as `UID:GID` |
| `keep_free` | Percent of the disk that `copy` leaves free |
| `prefer` | Region order, best first, separated by commas |

Regions you can use in `prefer` are `usa`, `world`, `europe`, `uk`, `united kingdom`, `australia`, `japan`, `asia`, `korea`, `germany`, `france`, `spain`, `italy`, `netherlands`, `sweden`, `portugal`, `russia`, `brazil`, `china`, `taiwan`, `canada`, `scandinavia`, and `unknown` for games without a region in their name.

### One system only

Add a section with the name of the script to change a setting for that system. Any setting from the table works, plus these two:

| Setting | What it is |
|---|---|
| `src` | The games folder of this system in the collection |
| `dst` | The games folder of this system in RomM |

You only need `src` and `dst` if a script cannot find the folder by itself.

```ini
[psp]
src = /path/to/collection/Sony/PSP
prefer = europe,usa,japan
```

### One run only

Options on the command line win over `config.ini`: `--src`, `--dst`, `--prefer`, `--keep-free`, `--owner` and `--removed`. Add `--help` to a command to see which ones it takes.

### Disk space on a Kubernetes node

If the library is on the same disk as the container images, keep `keep_free` above the level where Kubernetes starts evicting pods (`imagefs.available` and `nodefs.available` in the kubelet settings).

## The lists

The lists are plain text in `lists/`, one game per line, most important first. Edit them as you like. Other names of a game follow after `|`:

```
Contra III - The Alien Wars | Super Probotector - Alien Rebels
```

How they were made:

* **Top 100:** chosen by hand. This is an opinion, not an official ranking.
* **After that:** a second hand picked part for NES, SNES, Mega Drive and PlayStation. The rest is ordered by a score from sales figures, review scores, and how many regions and other systems a game was released on.
* For Master System and Game Gear there is hardly any sales data, so the order after the first 100 is rough.
* Titles were checked against the No Intro and Redump name lists.

## DOS

DOS games need to be packed in a special way to start in the browser. `dos.py` does that, and [docs/DOS.md](docs/DOS.md) explains the problem and the other fixes.

## Tests

```bash
python3 -m unittest discover tests
```
