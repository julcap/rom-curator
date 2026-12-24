# rom-curator

Instead of cherry picking games for each system every time, this repo keeps track of the best ones. It also helps manage the collection by finding duplicates and listing the games that are missing.

It works with two places:

* **The collection:** everything you have, usually on a NAS.
* **The library:** the games you actually play, in [RomM](https://github.com/rommapp/romm), a self hosted game library.

The scripts fill the library with the best games of each system, clear out the rest, and keep the collection in order. This repo contains no games, only lists of titles.

* **Previews first.** Nothing changes until you add `--apply`.
* **Never deletes.** Games are only moved to a holding folder, and you can put them back.
* **Careful with the collection.** Only `duplicates`, `organize` and `revert` can change it, and only with `--apply`. All other commands just read it.
* **No installation.** You only need Python 3.8 or newer.

## Quick start

1. Set your folders, see [Configuration](#configuration).
2. Run the scripts on a machine that can reach them. Commands for the library need both the collection and RomM, commands for the collection need only the collection.

Fill the library:

```bash
python3 snes.py --help                     # what the script can do
python3 snes.py copy --top 100             # preview copying the top 100
sudo python3 snes.py copy --top 100 --apply
sudo python3 snes.py copy --top 400 --apply
```

Scan the platform in RomM when a copy has finished, not while it runs. You only need `sudo` if the library belongs to another user.

Look after the collection:

```bash
python3 snes.py missing --top 200          # what you do not have yet
python3 snes.py duplicates                 # what you have more than once
python3 all.py check                       # problems in all systems
```

## How the collection is organized

The scripts expect one folder per maker, system and region:

```
Collection/
  Nintendo/
    Super Nintendo Entertainment System/
      Games/
        USA/
        Europe/
        Japan/
  Sony/
    PlayStation/
      Games/
        USA/
```

Region folders are optional, and `organize` creates them for you. Games are recognized by the title in the file name, so names in the style of No Intro and Redump work best, for example `Chrono Trigger (USA).zip`. Upper and lower case, punctuation, `The` at the start or the end, and Roman or normal numbers make no difference.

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

### File formats

If you have the same version of a game in more than one format, the first one in this table wins. Files with other endings are ignored.

| System | Formats |
|---|---|
| Nintendo Entertainment System | `nes`, `unf`, `unif`, `zip`, `7z` |
| Super Nintendo | `sfc`, `smc`, `zip`, `7z` |
| Nintendo 64 | `z64`, `n64`, `v64`, `zip`, `7z` |
| Nintendo GameCube | `rvz`, `ciso`, `gcz`, `iso`, `gcm`, `zip`, `7z` |
| PlayStation | `chd`, `pbp`, `zip`, `7z`, `cue`, `ccd`, `iso`, `bin`, `img` |
| PlayStation 2 | `chd`, `cso`, `iso`, `zip`, `7z`, `cue`, `bin` |
| PlayStation Portable | `cso`, `iso`, `chd`, `zip`, `7z`, `pbp` |
| Sega Mega Drive / Genesis | `md`, `gen`, `bin`, `smd`, `zip`, `7z` |
| Sega Master System | `sms`, `zip`, `7z` |
| Sega Game Gear | `gg`, `zip`, `7z` |
| Sega Saturn | `chd`, `pbp`, `zip`, `7z`, `cue`, `ccd`, `iso`, `bin`, `img` |
| Sega Dreamcast | `chd`, `gdi`, `cdi`, `zip`, `7z`, `cue`, `iso`, `bin` |

## Commands

| Command | What it does | Works on |
|---|---|---|
| `copy` | Copy games from the list to RomM | RomM |
| `prune` | Move games that are not on the list out of RomM | RomM |
| `undo` | Put back what `prune` moved | RomM |
| `list` | Show the list and where each game is | reads both |
| `missing` | Show games from the list that the collection lacks | reads the collection |
| `duplicates` | Find games you have more than once | collection |
| `organize` | Sort games into region folders | collection |
| `check` | Find missing discs, empty files and other problems | reads the collection |
| `revert` | Put back what `duplicates` or `organize` moved | collection |

Every command has its own help, for example `python3 snes.py prune --help`.

### Results in a file

All commands except `undo` and `revert` take `-o`:

```bash
python3 snes.py missing -o txt            # snes_missing.txt
python3 snes.py missing -o json           # snes_missing.json
python3 snes.py missing -o ~/wanted.csv   # any file name with txt, json or csv
```

### All systems at once

```bash
python3 all.py missing --top 100
python3 all.py check -o json              # one file per system
```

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
| `-o OUT` | Write the result to a file |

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

### missing

Shows which games from the list are not in the collection.

```bash
python3 snes.py missing --top 200
python3 snes.py missing --top 200 --region usa,europe
```

A game counts as missing if no region has it, or if discs or tracks are missing. With `--region` it looks at each region on its own and tells you which other regions you do have. Some games were never released in a region, so not every gap can be filled.

The txt file has one title per line, ready to use as a shopping list or with `copy --extra`.

### duplicates

Finds games that are in the collection more than once. Betas, demos and hacks are left out.

```bash
python3 psx.py duplicates                     # show them
python3 psx.py duplicates --match loose
python3 psx.py duplicates --apply             # move the extra copies
```

| `--match` | What counts as a duplicate |
|---|---|
| `exact` | The same game, region and version, in another format or folder |
| `loose` | Also other revisions, languages and editions from the same region |
| `content` | Files with exactly the same content under any name. Slow, because it reads the files |

The same game from two regions is not a duplicate. The best copy stays: complete first, then the best format, then an original release, then the newest revision. If the script cannot be sure, for example with one file against several discs or names that are not quite the same, it shows the game but does not move it.

Be careful with `loose`: it also finds special editions that you may want to keep, so read the result before you use `--apply`.

Extra copies go to the folder set as `to_delete`. Deleting them is up to you.

### organize

Sorts the games into region folders:

```
Games/USA/Chrono Trigger (USA).zip
Games/Europe/Terranigma (Europe).zip
```

The first region in the file name decides, so `(USA, Europe)` goes to `USA`. A game without a region in its name stays in the region folder it is in, or goes to `Unknown`. The files of a disc stay together, and existing files are never overwritten.

```bash
python3 snes.py organize                      # preview
python3 snes.py organize --apply
```

### check

Shows missing discs and tracks, tracks without a cue file, empty files, games without a region and games in the wrong region folder.

### revert

`duplicates` and `organize` write a log to `logs/` for everything they move. `revert` uses it to put the files back:

```bash
python3 snes.py revert logs/organize_snes_20260101_120000.jsonl --apply
```

### Where to run them

`duplicates --apply`, `organize --apply` and `revert --apply` need write access to the collection. If one machine only has it mounted read only, run them on the NAS itself or on another computer with the share mounted. The commands for the collection do not need RomM.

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
| `to_delete` | Where `duplicates` moves extra copies to. It must be on the same share as the collection, but outside the games folders |
| `owner` | Owner of the copied files when a script runs with `sudo`, as `UID:GID` |
| `keep_free` | Percent of the disk that `copy` leaves free |
| `prefer` | Region order, best first, separated by commas |

Regions you can use in `prefer` are `usa`, `world`, `europe`, `uk`, `united kingdom`, `australia`, `canada`, `japan`, `asia`, `korea`, `china`, `taiwan`, `hong kong`, `india`, `brazil`, `latin america`, `mexico`, `germany`, `france`, `spain`, `italy`, `netherlands`, `belgium`, `austria`, `switzerland`, `portugal`, `greece`, `ireland`, `scandinavia`, `sweden`, `norway`, `denmark`, `finland`, `poland`, `russia`, `new zealand`, `south africa`, and `unknown` for games without a region in their name.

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

Options on the command line win over `config.ini`: `--src`, `--dst`, `--prefer`, `--keep-free`, `--owner`, `--removed` and `--to-delete`. Add `--help` to a command to see which ones it takes.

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

DOS games need to be packed in a special way to start in RomM's browser player. `dos.py` does that:

```bash
python3 dos.py pack /path/to/dos /path/to/packed            # preview
python3 dos.py pack /path/to/dos /path/to/packed --apply
```

[docs/DOS.md](docs/DOS.md) explains why, and what to do about crashes and controllers.

## What is where

| Path | What it is |
|---|---|
| `snes.py`, `psx.py` and so on | One script per system |
| `all.py` | Runs a command for every system |
| `dos.py` | Packs DOS games |
| `lists/` | The ranked games per system |
| `keep/` | Games that `prune` leaves alone, one file per system |
| `logs/` | What `duplicates` and `organize` moved, needed for `revert`. Not stored in git |
| `config.example.ini` | Example for your own `config.ini` |
| `romtop/` | The code that all scripts share |
| `docs/` | More about DOS games |
| `tests/` | Automatic tests |

## Tests

```bash
python3 -m unittest discover tests
```
