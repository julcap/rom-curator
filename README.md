# rom-curator

Instead of cherry picking games for each system every time, this repo keeps a curated rom list along your favourites. It also helps manage the collection by finding duplicates and listing the games that are missing.

It works with two places:

* **The collection:** everything you have, usually on a NAS.
* **The library:** the games you actually play, in [RomM](https://github.com/rommapp/romm), a self hosted game library.

It fills the library with the best games of each system, clears out the rest, and keeps the collection in order. This repo contains no games, only lists of titles.

* **Previews first.** No game is copied or moved until you add `--apply`.
* **Never deletes.** Games are only moved to a holding folder, and you can put them back.
* **Careful with the collection.** Only `duplicates`, `organize`, `zip`, `convert`, `verify --rename` and `revert` can change it, and only with `--apply`. All other commands just read it.
* **No installation.** You only need Python 3.8 or newer. `convert`, and `verify` for some disc formats, use [other programs](#other-programs).
* **Offline.** Only `verify --download` goes online, to get lists of checksums.

## Quick start

1. Set your folders, see [Configuration](#configuration).
2. Run `romtop.py` on a machine that can reach them. Commands for the library need both the collection and RomM, commands for the collection need only the collection.

Fill the library:

```bash
python3 romtop.py --system snes --help           # all commands and options
python3 romtop.py --system snes copy --top 100   # preview copying the top 100
sudo python3 romtop.py --system snes copy --top 100 --apply
sudo python3 romtop.py --system snes copy --top 400 --apply
sudo python3 romtop.py --system snes sync --top 100 --apply   # copy the top 100, and move out the rest
```

Scan the platform in RomM when a copy has finished, not while it runs. You only need `sudo` if the library belongs to another user.

Look after the collection:

```bash
python3 romtop.py --system snes missing --top 200   # what you do not have yet
python3 romtop.py --system snes duplicates          # what you have more than once
python3 romtop.py --system snes organize            # split mixed games into region folders
python3 romtop.py --system snes zip                 # zip unzipped games
python3 romtop.py check                             # problems in all systems
python3 romtop.py --system snes verify --download   # damaged and unknown files
python3 romtop.py --system psx convert              # make disc games smaller
```

## How the collection is organized

`romtop.py` expects one folder per maker, system and region:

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

**Each system is found by itself.** You only set the base folder. The script looks in the folder of the maker for the system, by the names in `folders.ini`, and in that folder for the games, as set in `layout`. If it finds nothing, it stops and shows the names it looked for. See [Folder names](#folder-names) to change them.

**All regions are searched.** It looks in the games folder and in every folder below it, so you never have to name the regions. Region folders are optional, and `organize` creates them for you. If your folders look different, change [`layout`](#layout).

**The region of a game** comes from its file name, such as `(USA)` or `(Europe)`. If the name has none, it comes from the region folder.

**Skipped folders:** folders that start with `.`, `@`, `#` or `_`, such as `@eaDir` on a Synology NAS or `_to_delete`.

**Names:** games are recognized by the title in the file name, so names in the style of No Intro and Redump work best, for example `Chrono Trigger (USA).zip`. Upper and lower case, punctuation, `The` at the start or the end, and Roman or normal numbers make no difference.

## Systems

| Name | System | Games on the list | RomM folder | Plays in the browser |
|---|---|---|---|---|
| `nes` | Nintendo Entertainment System | 2,108 | `nes` | yes |
| `snes` | Super Nintendo | 2,159 | `snes` | yes |
| `n64` | Nintendo 64 | 502 | `n64` | yes |
| `gamecube` | Nintendo GameCube | 932 | `ngc` | no |
| `wii` | Nintendo Wii | 2,130 | `wii` | no |
| `wiiu` | Nintendo Wii U | 247 | `wiiu` | no |
| `switch` | Nintendo Switch | 19,090 | `switch` | no |
| `psx` | PlayStation | 5,814 | `psx` | yes |
| `ps2` | PlayStation 2 | 5,988 | `ps2` | no |
| `psp` | PlayStation Portable | 2,790 | `psp` | yes |
| `megadrive` | Sega Mega Drive / Genesis | 1,274 | `genesis` | yes |
| `mastersystem` | Sega Master System | 470 | `sms` | yes |
| `gamegear` | Sega Game Gear | 400 | `gamegear` | yes |
| `saturn` | Sega Saturn | 1,333 | `saturn` | yes |
| `dreamcast` | Sega Dreamcast | 889 | `dc` | no |
| `gb` | Game Boy | 1,358 | `gb` | yes |
| `gbc` | Game Boy Color | 1,360 | `gbc` | yes |
| `gba` | Game Boy Advance | 2,077 | `gba` | yes |
| `nds` | Nintendo DS | 5,072 | `nds` | yes |
| `virtualboy` | Virtual Boy | 24 | `virtualboy` | yes |
| `segacd` | Sega CD / Mega CD | 248 | `segacd` | yes |
| `sega32x` | Sega 32X | 34 | `sega32` | yes |
| `pcengine` | PC Engine / TurboGrafx 16 | 334 | `tg16` | yes |
| `atari2600` | Atari 2600 | 552 | `atari2600` | yes |
| `atari7800` | Atari 7800 | 59 | `atari7800` | yes |
| `lynx` | Atari Lynx | 77 | `lynx` | yes |
| `colecovision` | ColecoVision | 140 | `colecovision` | yes |
| `ngpc` | Neo Geo Pocket Color | 83 | `neo-geo-pocket-color` | yes |
| `fds` | Famicom Disk System | 267 | `fds` | yes |
| `ngp` | Neo Geo Pocket | 9 | `neo-geo-pocket` | yes |
| `wonderswan` | WonderSwan | 113 | `wonderswan` | yes |
| `wonderswancolor` | WonderSwan Color | 92 | `wonderswan-color` | yes |
| `pcenginecd` | PC Engine CD / TurboGrafx CD | 449 | `turbografx-cd` | yes |
| `supergrafx` | PC Engine SuperGrafx | 5 | `supergrafx` | yes |
| `atari5200` | Atari 5200 | 73 | `atari5200` | yes |
| `jaguar` | Atari Jaguar | 59 | `jaguar` | yes |
| `c64` | Commodore 64 | 2,638 | `c64` | yes |
| `vic20` | Commodore VIC 20 | 173 | `vic-20` | yes |
| `zxspectrum` | ZX Spectrum | 17,440 | `zxs` | yes |
| `cpc` | Amstrad CPC | 3,021 | `acpc` | yes |
| `neogeo` | Neo Geo | 153 | `neogeomvs` | yes |
| `arcade` | Arcade | 2,388 | `arcade` | yes |
| `dos` | DOS | 13,763 | `dos` | yes |

The name is what you give to `--system`. `python3 romtop.py systems` shows them too, and which ones have their folders.

Each list has every known game of the system, the best ones first. See [The lists](#the-lists).

### File formats

If you have the same version of a game in more than one format, the first one in this table wins. Files with other endings are ignored.

| System | Formats |
|---|---|
| Nintendo Entertainment System | `nes`, `unf`, `unif`, `zip`, `7z` |
| Super Nintendo | `sfc`, `smc`, `zip`, `7z` |
| Nintendo 64 | `z64`, `n64`, `v64`, `zip`, `7z` |
| Nintendo GameCube | `rvz`, `ciso`, `gcz`, `iso`, `gcm`, `zip`, `7z` |
| Nintendo Wii | `rvz`, `wbfs`, `wia`, `ciso`, `gcz`, `iso`, `zip`, `7z` |
| Nintendo Wii U | `wua`, `wux`, `wud`, `zip`, `7z` |
| Nintendo Switch | `nsp`, `xci`, `nsz`, `xcz`, `zip`, `7z` |
| PlayStation | `chd`, `pbp`, `zip`, `7z`, `cue`, `ccd`, `iso`, `bin`, `img` |
| PlayStation 2 | `chd`, `cso`, `iso`, `zip`, `7z`, `cue`, `bin` |
| PlayStation Portable | `cso`, `iso`, `chd`, `zip`, `7z`, `pbp` |
| Sega Mega Drive / Genesis | `md`, `gen`, `bin`, `smd`, `zip`, `7z` |
| Sega Master System | `sms`, `zip`, `7z` |
| Sega Game Gear | `gg`, `zip`, `7z` |
| Sega Saturn | `chd`, `pbp`, `zip`, `7z`, `cue`, `ccd`, `iso`, `bin`, `img` |
| Sega Dreamcast | `chd`, `gdi`, `cdi`, `zip`, `7z`, `cue`, `iso`, `bin` |
| Game Boy | `gb`, `zip`, `7z` |
| Game Boy Color | `gbc`, `gb`, `zip`, `7z` |
| Game Boy Advance | `gba`, `zip`, `7z` |
| Nintendo DS | `nds`, `zip`, `7z` |
| Virtual Boy | `vb`, `vboy`, `zip`, `7z` |
| Sega CD / Mega CD | `chd`, `zip`, `7z`, `cue`, `iso`, `bin` |
| Sega 32X | `32x`, `zip`, `7z` |
| PC Engine / TurboGrafx 16 | `pce`, `zip`, `7z` |
| Atari 2600 | `a26`, `bin`, `zip`, `7z` |
| Atari 7800 | `a78`, `bin`, `zip`, `7z` |
| Atari Lynx | `lnx`, `lyx`, `zip`, `7z` |
| ColecoVision | `col`, `rom`, `zip`, `7z` |
| Neo Geo Pocket Color | `ngc`, `ngp`, `zip`, `7z` |
| Famicom Disk System | `fds`, `qd`, `zip`, `7z` |
| Neo Geo Pocket | `ngp`, `zip`, `7z` |
| WonderSwan | `ws`, `zip`, `7z` |
| WonderSwan Color | `wsc`, `ws`, `zip`, `7z` |
| PC Engine CD / TurboGrafx CD | `chd`, `zip`, `7z`, `cue`, `iso`, `bin` |
| PC Engine SuperGrafx | `sgx`, `pce`, `zip`, `7z` |
| Atari 5200 | `a52`, `bin`, `zip`, `7z` |
| Atari Jaguar | `j64`, `jag`, `zip`, `7z` |
| Commodore 64 | `d64`, `g64`, `nib`, `crt`, `t64`, `tap`, `prg`, `zip`, `7z` |
| Commodore VIC 20 | `crt`, `prg`, `d64`, `a0`, `60`, `40`, `20`, `zip`, `7z` |
| ZX Spectrum | `tzx`, `tap`, `z80`, `sna`, `dsk`, `zip`, `7z` |
| Amstrad CPC | `dsk`, `cdt`, `sna`, `cpr`, `zip`, `7z` |
| Neo Geo | `zip` |
| Arcade | `zip` |

### Arcade and Neo Geo

* **File names are codes**, such as `mslug.zip` for Metal Slug. The lists have both, so you can search by title: `python3 romtop.py --system neogeo search metal slug`.
* **Never rename or mix these files.** Each set works only with the emulator version it was made for. `arcade` uses the MAME 2003 Plus set and `neogeo` the FinalBurn Neo set, which match the emulators in RomM's browser player.
* **Neo Geo needs a BIOS:** upload `neogeo.zip` from the same set in RomM, as firmware of the Neo Geo platform.
* **Fewer commands:** `duplicates`, `organize`, `zip` and `check` are not there for these two, because the sets have to stay as they are.

### Systems that need a BIOS in RomM

These games do not start without their BIOS. Upload it in RomM, as firmware of that platform:

| System | File |
|---|---|
| Sega CD / Mega CD | `bios_CD_U.bin`, `bios_CD_E.bin` and `bios_CD_J.bin`, one per region |
| ColecoVision | `colecovision.rom` |
| Atari Lynx | `lynxboot.img` |
| Atari 5200 | `5200.rom` |
| Famicom Disk System | `disksys.rom` |
| PC Engine CD / TurboGrafx CD | `syscard3.pce` |

### Commodore 64

There are several kinds of C64 collections. `folders.ini` takes a folder called `Commodore 64 (PP)` first, with exact copies of the original disks (`nib`), and `Commodore 64` if that is not there. For another one, such as `Commodore 64 (Tapes)`, change the [folder name](#folder-names).

### Wii, Wii U and Switch

These systems have their own habits, so `romtop.py` treats them a little differently:

* **Names with an ID:** the region of a Wii game can also come from its ID, such as `Mario Kart Wii [RMCE01]`. If a file only has an ID or a meaningless name, the title comes from its folder, such as `Mario Kart Wii [RMCE01]/RMCE01.wbfs` or `Super Mario Odyssey [NSP]/abc.nsp`.
* **Split Wii games:** `wbfs` and `wbf1` files stay together.
* **Updates and DLC:** `copy` takes only the game itself, so add updates and DLC yourself. They are recognized by the ID in the name, by `[Update]` or `[DLC]`, or by a folder with that name. `organize` keeps them with their game, and `duplicates` leaves them alone. Games with the same name but another ID are only shown.
* **Folder games:** Wii U games that are unpacked into `code`, `content` and `meta` folders are not supported.
* **Size:** these games are big, so look at the total in the preview first. `--max-gb` sets a limit.

RomM can store these games, but cannot play them in the browser. See [What to copy for](#what-to-copy-for).

## Commands

| Command | What it does | Works on |
|---|---|---|
| `copy` | Copy games from the list to RomM | RomM |
| `sync` | `copy` and `prune` in one go | RomM |
| `prune` | Move games that are not on the list out of RomM | RomM |
| `remove` | Take a game out of RomM by name | RomM |
| `undo` | Put back what `prune`, `sync` and `remove` moved | RomM |
| `list` | Show the list and where each game is | reads both |
| `search` | Find a game by part of its name | reads both |
| `missing` | Show games from the list that the collection lacks | reads the collection |
| `duplicates` | Find games you have more than once | collection |
| `organize` | Sort games into region folders | collection |
| `zip` | Put each unzipped game in a zip | collection |
| `convert` | Make disc images smaller, as `chd` or `rvz` | collection |
| `check` | Find missing discs, empty files and other problems | reads the collection |
| `verify` | Find damaged, changed and unknown files with checksums | reads the collection |
| `logs` | Show what earlier commands moved | `logs/` |
| `revert` | Undo one of those moves | both |
| `favorites` | Choose games to always copy and never prune | `favorites/` |
| `config` | Show or change the settings | `config.ini` |

### Help

Add `--help` anywhere in a command, and it shows what is possible at that place, with examples that you can copy:

| Command | What it shows |
|---|---|
| `romtop.py --help` | All commands |
| `romtop.py --system --help` | The names of all systems |
| `romtop.py --system c64 --help` | The commands for the Commodore 64 |
| `romtop.py --system c64 copy --help` | The options of `copy` for the Commodore 64 |
| `romtop.py --system c64 copy --target --help` | The values of one option |
| `romtop.py --system c64 copy --top 50 --help` | What you can still add to this command |
| `romtop.py --system c64 options` | Every option of every command |

* The order makes no difference: `copy --system c64 --help` and `help copy --system c64` show the same.
* A command with `--help` in it never runs, also not with `--apply`.
* After a mistake you get a short text with what is wrong, what you may have meant, and where to find the help.

**You only get what makes sense for the system.** The help, the options and the commands depend on `--system`. If you use a command that is not for a system, it says why:

| Command | Only for |
|---|---|
| `convert` | Disc systems with a smaller form: PlayStation, PlayStation 2, Saturn, Dreamcast, Sega CD and PC Engine CD (`chd`), GameCube and Wii (`rvz`) |
| `zip` | Cartridge systems, home computers and DOS |
| `verify` | All except Wii U and Switch, which have no public checksums |
| `duplicates`, `organize`, `check` | All except Arcade, Neo Geo and DOS |
| `pack` | DOS |

With more systems, `romtop.py --system snes,psx --help` shows which command is for which system.

### Results in a file

All commands except `undo`, `logs`, `revert`, `favorites`, `pack` and `config` take `-o`:

```bash
python3 romtop.py --system snes missing -o txt            # snes_missing.txt
python3 romtop.py --system snes missing -o json           # snes_missing.json
python3 romtop.py --system snes missing -o ~/wanted.csv   # any file name with txt, json or csv
```

### Choosing systems

```bash
python3 romtop.py systems                                            # the names of all systems
python3 romtop.py --system snes copy --top 100                       # one system
python3 romtop.py --system nes,snes,n64,wii copy --top 100 --apply   # only these, in this order
python3 romtop.py --skip dos,arcade copy --top 100                   # all except these
python3 romtop.py missing --top 100                                  # every system
python3 romtop.py check -o json                                      # one file per system
```

* Without `--system` or `--skip`, a command runs for all systems. `-s` is short for `--system`.
* A system that does not have a command is skipped. With an unknown name, nothing runs.
* Some things only work if you choose one system: `--src`, `--dst`, `--extra`, `--keep`, `-o` with a file name, and `favorites add` and `remove`.
* `--top` and `--max-gb` count for each system, not for all together.
* An option that a system does not have, such as `--prefer` for Arcade, is left out for that system. The last lines say so. If none of the systems has it, nothing runs.
* If one system fails, the others still run. The last lines say which ones did not finish, and the total size.

### What to copy for

RomM can store games for every system, but it cannot play all of them in the browser. GameCube, Wii, Wii U, Switch, PlayStation 2 and Dreamcast games can only be downloaded, to play them somewhere else. The target says what you want:

```bash
python3 romtop.py copy --top 100                         # as set in config.ini
python3 romtop.py copy --top 100 --target romm           # only systems that play in the browser
python3 romtop.py copy --top 100 --target all            # every system
python3 romtop.py --system ps2 copy --top 100            # PS2, whatever the target is
python3 romtop.py config set --target all                # keep it for the next time
python3 romtop.py --system ps2 config set --target all   # always take PS2 along, but not the others
```

| Target | What you get |
|---|---|
| `romm` | Games for the browser player of RomM. Systems that it cannot play are left out |
| `all` | Also the systems that RomM can only store |
| `retroarch` | Games for RetroArch, one system at a time. Needs `--dst` with a full path |
| `dosbox` | DOS games for DOSBox. Needs `--dst` with a full path |

* A system that you name with `--system` is always copied. If RomM cannot play it, you get a note.
* The last lines of a copy name the systems that were left out. `python3 romtop.py systems` shows which ones play in the browser.
* The target only matters for `copy` and `sync`. Games that are in RomM already stay there, and `missing`, `list` and the other commands still show every system.
* For [DOS](#dos), the target also decides how the games are packed.
* This is about RomM 5.4 with EmulatorJS. If a later version plays more systems, change `browser` in `romtop/systems.py`.

### How many games

`--top` says how many games of the list to use: `--top 10`, `--top 200`, or `--top all` for every known game. Your [favorites](#favorites) always come on top of that.

### copy

Copies games from the list to RomM. It skips what RomM already has and keeps the discs of a game together. Betas, demos and hacks are never copied.

```bash
python3 romtop.py --system psx copy --top 100                             # preview
python3 romtop.py --system psx copy --top 100 --prefer europe,usa,japan   # European versions first
python3 romtop.py --system psx copy --src Sony/PlayStation/Games/Europe   # European versions only
python3 romtop.py --system psx copy --title "Tekken 3"                    # one game instead of the list
```

You get one version of each game. If the collection has more, these rules decide, in this order:

1. A complete game, with no missing discs
2. The region that comes first in `prefer`
3. An original release, before a rerelease or an unlicensed one
4. The best [file format](#file-formats)
5. The newest revision

`prefer` only sets the order, it leaves nothing out. A game that you only have from Japan is still copied, and the preview says `not an English version`. To leave other regions out, point `--src` at one region folder.

* **One game:** `--title` needs the whole title, but not the region. If it finds nothing, it shows similar names. Use `search` if you are not sure of the title.
* **Games that are not on the list:** `prune` moves them out again, unless you add them to your [favorites](#favorites). The same goes for a game further down the list than the top you prune to. `copy` tells you when that applies.
* **Incomplete games** are skipped, unless you add `--incomplete`. Games with missing tracks are never copied.

| Option | What it does |
|---|---|
| `--apply` | Really copy |
| `--top N` | Use the first N games of the list, or `all` |
| `--prefer usa,europe,japan` | Region order, best first |
| `--src DIR` | Copy from this folder, see [Paths](#paths) |
| `--dst DIR` | Copy to this folder, see [Paths](#paths) |
| `--title NAME` | Copy this game instead of the list. Repeat it for more games |
| `--target TARGET` | Where the games have to run, see [What to copy for](#what-to-copy-for) |
| `--incomplete` | Also copy games with missing discs |
| `--extra FILE` | Copy more titles, one per line in a text file |
| `--max-gb GB` | Choose at most this much |
| `--keep-free PERCENT` | Leave this part of the disk free |
| `--owner UID:GID` | Owner of the copies when you use `sudo` |
| `-o OUT` | Write the result to a file |

### sync

Makes RomM match the list: it copies the top and your [favorites](#favorites), and then moves out the games that are not in it. It is `copy` and `prune` with the same `--top`.

```bash
python3 romtop.py sync --top 100                              # preview for all systems that play in the browser
sudo python3 romtop.py --system snes sync --top 100 --apply
```

* If copying fails, nothing is moved out.
* Games that are only in RomM and not in the collection stay, because they could not be copied again.
* It copies first, so the disk needs room for the new games before the old ones go.
* It takes the options of `copy`, except `--title`, `--extra` and `--incomplete`, and `--removed`.

### prune

Moves out of RomM every game that is not on the list.

```bash
python3 romtop.py --system psx prune --top 400                # preview
sudo python3 romtop.py --system psx prune --top 400 --apply   # move them
```

* A game only moves if the collection has it too. `--not-in-src` turns that check off.
* Your [favorites](#favorites) always stay. `--keep FILE` keeps more titles, from a text file with one per line.
* The games go to the folder set as `removed`. The space is only free after you delete that folder yourself.

### remove

Takes one or more games out of RomM by name. They go to the same folder as with `prune`.

```bash
python3 romtop.py --system snes remove --title "Shaq Fu"                     # preview
sudo python3 romtop.py --system snes remove --title "Shaq Fu" --apply
sudo python3 romtop.py --system snes remove --title "Shaq Fu" --keep-out --apply
```

* If the game is on the list, `copy` or `sync` can bring it back. `--keep-out` prevents that. It adds the title to `excluded/snes.txt`, and takes it out of your favorites.
* To allow it again, use `favorites add`, or take the line out of the file.
* The whole title is needed. If RomM does not have it, similar names are shown.

### favorites

Games you want no matter what, on a separate list. `copy` always takes them, also with `--top 10`, and `prune` never moves them out. If the disk has little room, they go first.

```bash
python3 romtop.py --system snes favorites add "Hagane - The Final Conflict" "Demon's Crest"
python3 romtop.py --system snes favorites remove "Demon's Crest"
python3 romtop.py favorites list   # of all systems
```

* The title has to be on the list of the system. If it is not, similar titles are shown. `--anyway` adds it as it is, for example for a translated game.
* `add` and `remove` change the file right away, without `--apply`. The games are in `favorites/snes.txt` and so on, which you can also edit yourself.
* `list` and `missing` show the favorites too. `copy --title` leaves them out, because it is about one game.
* `copy` says how many favorites the collection does not have, without naming them. `missing` shows which ones.
* The files are part of the repo, so your choice goes along to your other machines with git.

The repo comes with favorites for every system: the series that belong to it, such as Zelda, Sonic or Gran Turismo, and the puzzle games. Take out what you do not like, or delete a file to start without favorites for that system. The disc games among them need a lot of space, so look at the preview first.

### undo

Puts all games that `prune`, `sync` and `remove` moved out back. For only one of those moves, use [`revert`](#logs-and-revert).

```bash
sudo python3 romtop.py --system psx undo --apply
```

### list

Shows the ranked list and whether each game is `in dst` (RomM), `in src` (the collection, but not RomM), `incomplete` (discs or tracks are missing in the collection) or `missing`.

```bash
python3 romtop.py --system n64 list --top 100
python3 romtop.py --system n64 list --top 100 --in-src   # what you could still copy
```

| Option | Shows only games that are |
|---|---|
| `--missing` | in neither place, or incomplete in the collection |
| `--in-src` | in the collection, but not in RomM |
| `--in-dst` | in RomM |

You can combine them. The difference with the `missing` command: that one looks only at the collection, so it also shows games that RomM has but the collection lacks.

### search

Shows where a game is, in which versions, and its place on the list.

```bash
python3 romtop.py --system psx search final fantasy 7
python3 romtop.py search tekken   # in all systems
```

* The beginning of each word is enough, and `7` also finds `VII`.
* Other names from the list count too, so `probotector` also finds Contra.
* Updates, DLC, betas and incomplete games are shown as such.
* If the machine cannot reach RomM, it searches only the collection.

### missing

Shows which games from the list are not in the collection.

```bash
python3 romtop.py --system snes missing --top 200
python3 romtop.py --system snes missing --top 200 --region usa,europe
```

A game counts as missing if no region has it, or if discs or tracks are missing. With `--region` it looks at each region on its own and tells you which other regions you do have. Some games were never released in a region, so not every gap can be filled.

If the collection has a game with almost the same name, it is shown as `similar`. That is often a misspelled file name: rename the file, or add its name after a `|` in the list.

The txt file has one title per line, ready to use as a shopping list or with `copy --extra`.

### duplicates

Finds games that are in the collection more than once. Betas, demos and hacks are left out.

```bash
python3 romtop.py --system psx duplicates           # show them
python3 romtop.py --system psx duplicates --match loose
python3 romtop.py --system psx duplicates --apply   # move the extra copies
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

Point it at the games folder, not at one region folder. In a region folder it stops, because the games have nowhere to move to.

```bash
python3 romtop.py --system snes organize   # preview
python3 romtop.py --system snes organize --apply
```

**All games mixed in one folder?** If they are loose in the system folder, or next to the `Games` folder, `organize` moves them to where [`layout`](#layout) says, such as `Games/USA`, and creates the folders it needs. In the system folder it takes only loose games, region folders and folders with one game in them. It leaves all others alone, such as `Emulators` or `BIOS`, and names them.

For a mixed folder anywhere else, give the folder and the structure you want:

```bash
python3 romtop.py --system snes organize --src /mnt/usb/mixed --layout "Games/{region}"   # makes /mnt/usb/mixed/Games/USA and so on
python3 romtop.py --system snes organize --src /mnt/usb/mixed                             # makes /mnt/usb/mixed/USA and so on
```

The other commands look only in `Games` if that folder exists, so run `organize` first if there are games next to it.

### zip

Puts each unzipped game in a zip of its own, next to where it was.

```bash
python3 romtop.py --system snes zip   # preview
python3 romtop.py --system snes zip --apply
python3 romtop.py zip                 # preview for all systems
```

* Each zip is read back and compared with the original before anything is moved.
* The originals go to the folder set as `to_delete`. You need space for both until you delete them yourself.
* If a zip with that name exists already, the game is skipped.
* This is for all cartridge systems, such as SNES and Game Boy, and for [DOS](#dos). Disc games are left alone, because an emulator has to unpack the whole game before it starts. Formats such as `chd` and `rvz` are compressed and play directly.

### convert

Turns disc images into a smaller form that emulators play directly: `chd` or `rvz`. Nothing of the game is lost.

```bash
python3 romtop.py --system psx convert                              # preview
python3 romtop.py --system psx convert --title "Tekken 3" --apply   # try one game first
python3 romtop.py --system psx convert --top 100 --apply            # the top 100 and your favorites
```

| Systems | From | To | Program |
|---|---|---|---|
| PlayStation, PlayStation 2, Saturn, Dreamcast, Sega CD, PC Engine CD | `cue`, `gdi`, `iso`, and those in a `zip` or `7z` | `chd` | `chdman` |
| GameCube, Wii | `iso`, `gcm`, `wbfs`, `gcz`, `wia`, `ciso`, and those in a `zip` or `7z` | `rvz` | `dolphin-tool` |

* Each result is checked before the originals move to `to_delete`. If something fails, the originals stay where they are. You need space for both until you delete the originals yourself.
* `revert` puts the originals back.
* Skipped: `pbp`, `cso` and `nkit` files, incomplete games, and archives with more than one disc.
* It takes a while, often minutes per game. Stop it with Ctrl+C whenever you like, and run it again to go on.
* Not for PSP, because not every PSP emulator reads `chd`. Cartridge games are small already, so `zip` is enough for them.

### check

Shows missing discs and tracks, tracks without a cue file, empty files, games without a region and games in the wrong region folder. It looks at names and sizes only. To look inside the files, use `verify`.

### verify

Reads the games and compares them with the checksums of official dumps, from No Intro, Redump and TOSEC.

```bash
python3 romtop.py --system snes verify --download    # the first time: get the checksums
python3 romtop.py --system snes verify --top 100     # only the top 100 and your favorites
python3 romtop.py --system snes verify --rename      # preview giving files their official name
```

| Result | What it means |
|---|---|
| `good` | The same as the official dump |
| `intact` | Not damaged, but this kind of file cannot be compared, such as `chd` |
| `wrong name` | A good dump, but the file has the name of another game or region |
| `unknown` | Not on the list. Normal for betas, translations, hacks and homebrew |
| `broken` | Damaged or not complete. `copy` and `sync` leave these out |
| `not checked` | This kind of file has no checksums, or a program is missing |

* **It only reads.** Only `--rename --apply` changes names, and `revert` undoes that.
* **It remembers** what it checked in `checksums/`, and next time reads only new and changed files. `--again` reads everything again. You can stop it with Ctrl+C and go on later.
* **Reading everything over a network is slow.** `--quick` believes the checksums inside zip and 7z files. That finds wrong and unknown games, but not damaged ones.
* **Your own lists:** put `dat` or `xml` files from No Intro or Redump in `checksums/snes/`, and it uses those too.
* **Unknown is not bad.** The lists do not have everything, mostly for older computers and Arcade.
* **Disks with two sides:** the public list for the C64 often has only one of them. If that side is right, the game counts as `good`, and the file from `-o` says which side could not be compared.

### logs and revert

Every command that moves or renames games writes down what it did. `logs` shows those moves, `revert` undoes one of them:

```bash
python3 romtop.py logs                                             # everything, newest last
python3 romtop.py logs organize_snes_20260101_120000               # the files of one of them
python3 romtop.py revert organize_snes_20260101_120000             # preview
python3 romtop.py revert organize_snes_20260101_120000 --apply
```

* You do not need `--system`, because the name says it already. With `--system snes logs` you see only that system.
* `logs` also shows if all files are still there, so that you can go back.
* After `revert` of `zip` or `convert`, the new files are in the `to_delete` folder.

### Other programs

| Program | Needed for | How to get it |
|---|---|---|
| `chdman` | `convert` to `chd`, `verify` of `chd` files | Mac: `brew install rom-tools`. Debian and Ubuntu: `apt install mame-tools` |
| `dolphin-tool` | `convert` to `rvz`, `verify` of `rvz`, `wbfs` and similar | Comes with the Dolphin emulator, or `npm install -g dolphin-tool` |
| `7z` | `convert` and `verify` of `7z` files | Mac: `brew install sevenzip`. Debian and Ubuntu: `apt install 7zip` |

If one is missing, the command says so and changes nothing.

### Where to run them

`duplicates`, `organize`, `zip`, `convert`, `verify --rename` and `revert` with `--apply` need write access to the collection. If one machine only has it mounted read only, run them on the NAS itself or on another computer with the share mounted. The commands for the collection do not need RomM.

## Configuration

Settings live in `config.ini`, next to `romtop.py`. Create it from the example and edit it:

```bash
cp config.example.ini config.ini
```

`config.ini` is not stored in git, so your own paths stay on your machine.

### From the command line

You can edit the file yourself, or let the `config` command do it:

```bash
python3 romtop.py config set --collection /mnt/nas/Collection --rom-destination /srv/romm/roms   # for all systems
python3 romtop.py --system snes config set --src Nintendo/SNES/Games --prefer europe,usa         # for this system only
python3 romtop.py --system snes config                                                           # what is used, and why
python3 romtop.py --system snes config unset --prefer                                            # remove it again
```

| Action | What it does |
|---|---|
| `view`, or no action | Shows every setting, where it comes from, and the folders the script will use |
| `set` | Changes one or more settings |
| `unset` | Removes settings from `config.ini`, so that the shared or built in value is used again |

* Without `--system`, it changes the settings that all systems share. With `--system nes,snes` only those two. A value for one system wins.
* `set` and `unset` change `config.ini` right away, without `--apply`. They create the file if needed, keep your comments, and show the old and the new value.
* Every setting below has an option with the same name, with `-` instead of `_`, such as `--keep-free`. The [folder names](#folder-names) are `--collection-folders` and `--destination-folders`.
* The settings `romm` and `[romm folders]` from older versions still work. They are now called `rom_destination` and `[destination folders]`, and `set` replaces the old name when you change one.
* Values that cannot work are refused. A `src` or `dst` folder that does not exist gives a note.

### Settings for all systems

Settings under `[DEFAULT]` apply to every system:

| Setting | What it is |
|---|---|
| `collection` | The collection on the NAS, with a folder per maker and system: `<collection>/<maker>/<system>` |
| `layout` | Where the games are inside a system folder, see [Layout](#layout) |
| `rom_destination` | Where the games go, such as the RomM library, with one folder per system |
| `target` | What a copy for all systems takes: `romm` or `all`, see [What to copy for](#what-to-copy-for) |
| `removed` | Where `prune`, `sync` and `remove` move games to. It must be on the same disk as the RomM library, but outside it |
| `to_delete` | Where `duplicates` moves extra copies to, and `zip` and `convert` the originals. It must be on the same share as the collection, but outside the games folders |
| `owner` | Owner of the copied files when a script runs with `sudo`, as `UID:GID` |
| `keep_free` | Percent of the disk that `copy` leaves free |
| `prefer` | Region order, best first, separated by commas |

Regions you can use in `prefer` are `usa`, `world`, `europe`, `uk`, `united kingdom`, `australia`, `canada`, `japan`, `asia`, `korea`, `china`, `taiwan`, `hong kong`, `india`, `brazil`, `latin america`, `mexico`, `germany`, `france`, `spain`, `italy`, `netherlands`, `belgium`, `austria`, `switzerland`, `portugal`, `greece`, `ireland`, `scandinavia`, `sweden`, `norway`, `denmark`, `finland`, `poland`, `russia`, `new zealand`, `south africa`, and `unknown` for games without a region in their name.

### Layout

`layout` says where the games are inside a system folder. `{region}` stands for the region folders, such as `USA`, `Europe` and `Japan`:

| `layout` | Where the games are |
|---|---|
| `Games/{region}` | `Games/USA`, `Games/Europe`, `Games/Japan` and so on |
| `Games` | All together in `Games` |
| `{region}` | `USA`, `Europe` and so on, directly in the system folder |
| `.` | Directly in the system folder |

`Games` can be any other folder name. You can also set `layout` in the section of one system.

* With `{region}`, `organize` sorts games into region folders and `check` reports games in the wrong one. Without it, `organize` stops and `check` ignores region folders.
* If a system does not have the folder from `layout`, the script looks in the whole system folder. `organize` can create it.
* Folders below are always searched, whatever the layout is.
* `layout` is about the collection. With `--src` you give the games folder yourself.

### Folder names

`collection` and `rom_destination` are only the base folders. The names of the system folders inside them are in `folders.ini`, one line per system:

| Section | What it is for |
|---|---|
| `[collection folders]` | The folder of the system in the collection: `<collection>/<maker>/<name>` |
| `[destination folders]` | The folder of the system in the destination: `<rom_destination>/<name>` |

To use other names, add the section and the line to your `config.ini`. It replaces the line for that system, all others stay as they are:

```ini
[collection folders]
snes = Super Nintendo, SuperNintendo, My SNES games

[destination folders]
snes = snes
```

* Separate names with commas. If more than one of the folders exists, the first name wins.
* Upper and lower case, spaces and punctuation make no difference, so `Super Nintendo` also finds `super-nintendo`.
* The name of the maker in front is fine too, so `GameCube` also finds `Nintendo - GameCube`.
* If RomM has none of the folders, `copy` creates the first name, so that has to be a name that RomM knows.

These are names, not paths. For a folder somewhere else, use `src` and `dst`.

### One system only

Add a section with the name of the system to change a setting for that system. Any setting from the table works, plus these two:

| Setting | What it is |
|---|---|
| `src` | The games folder of this system in the collection |
| `dst` | The games folder of this system in RomM |

You only need `src` and `dst` for a folder that is somewhere else. If only the name differs, [Folder names](#folder-names) is easier. See [Paths](#paths) for how to write them.

```ini
[psp]
src = Sony/PSP/Games
prefer = europe,usa,japan
```

### One run only

Options on the command line win over `config.ini`: `--src`, `--dst`, `--target`, `--prefer`, `--keep-free`, `--owner`, `--layout`, `--removed` and `--to-delete`. [Help](#help) shows which ones a command takes.

### Paths

`src` and `dst` work the same way in `config.ini` and on the command line:

| Path | Where it points |
|---|---|
| Relative, such as `Nintendo/Wii/Games` | `src` starts at the `collection` folder, `dst` at the `rom_destination` folder |
| Absolute, such as `/mnt/usb/wii` | Exactly there. The folders in `config.ini` are not used |

```bash
python3 romtop.py --system wii copy --src Nintendo/Wii/Games/Europe --dst wii   # inside the configured folders
python3 romtop.py --system wii copy --src /mnt/usb/wii --dst /srv/games/wii     # exactly these folders
python3 romtop.py --system wii copy --src /mnt/usb/wii --dst wii                # one of each
```

* A relative path never starts at the folder you are in, not even with `./` in front. Watch out for tab completion, which fills in paths from the folder you are in.
* `src` includes all folders below it. `Sony/PlayStation/Games` covers every region, `Sony/PlayStation/Games/Europe` only one.
* An absolute path replaces only that one folder. Other settings, such as `keep_free` and `prefer`, still come from `config.ini`.
* `copy` creates the `dst` folder if it does not exist, but the folder above it has to be there.
* Use absolute paths for `removed` and `to_delete`.

### Disk space on a Kubernetes node

If the library is on the same disk as the container images, keep `keep_free` above the level where Kubernetes starts evicting pods (`imagefs.available` and `nodefs.available` in the kubelet settings).

## The lists

The lists are plain text in `lists/`, one game per line, most important first. Edit them as you like. Other names of a game follow after `|`:

```
Contra III - The Alien Wars | Super Probotector - Alien Rebels
```

How they were made:

* **Top 100:** chosen by hand. This is an opinion, not an official ranking.
* **101 to 400:** a second hand picked part for some systems, the rest ordered by sales figures, review scores, and how many regions and other systems a game was released on. Switch, DOS, Arcade and Neo Geo are chosen by hand, because there is no open sales data for them.
* **After that:** all other known games, also from Japan. The ones with good sales and reviews come first, but for most of them there is no data, so do not read much into the order far down the list.

What to know about the full lists:

* **Names from other regions:** the same game can be on the list twice, if it had another name in another region. `missing --top all` then shows the name you do not have.
* **Left out:** demos, betas, cheat discs, test cartridges, homebrew, hacks and pornographic games.
* **Switch** has every game from the eShop, so with `--top all` it is very long. New games keep coming, so it is never complete. Games for Switch 2 only are not on it.
* **DOS** also has many small shareware and educational programs.
* **Arcade** has the games that work in MAME 2003 Plus, one version of each.
* **PSP** also has the games that were only sold online. For Wii these are left out, because they are not disc games.

Titles come from No Intro and Redump, for Wii U from GameTDB, for Switch from titledb, for DOS from the libretro database, for Arcade from MAME 2003 Plus and for Neo Geo from FinalBurn Neo. ZX Spectrum, Amstrad CPC and part of the other home computers come from TOSEC.

## DOS

DOS games need to be packed in a special way to start in RomM's browser player. The system `dos` works like the others, and gives each game the form it needs while copying:

```bash
python3 romtop.py --system dos copy --top 100                                  # preview
python3 romtop.py --system dos copy --top 100 --apply                          # copy, and pack where needed
python3 romtop.py --system dos copy --target dosbox --dst ~/dosgames --apply   # unzipped games for DOSBox
python3 romtop.py --system dos zip                                             # preview storing the collection as zips
python3 romtop.py --system dos missing --top 400 -o txt                        # write dos_missing.txt, a list of the games to look for
```

* **What counts as a game:** a zip, a folder called `Game.pc`, or a folder with a program (`exe`, `com` or `bat`) directly in it. Names such as `Alone_In_The_Dark` are recognized.
* **`copy` converts by itself.** It looks at how each game is stored (folder, zip, or a zip inside a zip) and makes what the engine needs. The collection itself does not change.

  | Option | What you get | For |
  |---|---|---|
  | `--target romm` | a zip inside a zip | RomM's browser player |
  | `--target retroarch` | a normal zip | RetroArch with DOSBox Pure |
  | `--target dosbox` | a folder called `Game.pc` | DOSBox and RetroStation |

* **`--target retroarch` and `--target dosbox`** need `--dst` with a full path outside the RomM library.
* **Storing the collection:** `zip` turns each game folder into one normal zip. It compares the zip with the folder first, then moves the folder to `to_delete`. `revert` undoes it.
* **Games that are in RomM already** but not packed are packed again. The old ones move to `<removed>/dos-before-packing`.
* **Broken files** and games without a DOS program are not copied. `missing` counts them as missing.
* **Start menu:** a game with a `dosbox.bat` starts by itself. Use `--no-autostart` to always get the menu.
* **Commands:** `copy`, `prune`, `undo`, `list`, `missing`, `search`, `sync`, `remove`, `verify`, `zip`, `logs`, `revert` and `config`.

To pack a whole folder without looking at the list:

```bash
python3 romtop.py --system dos pack /path/to/dos /path/to/packed   # preview
python3 romtop.py --system dos pack /path/to/dos /path/to/packed --apply
```

[docs/DOS.md](docs/DOS.md) explains why, and what to do about crashes and controllers.

## What is where

| Path | What it is |
|---|---|
| `romtop.py` | The script |
| `romtop/dos.py` | Packs DOS games |
| `romtop/guide.py` | Makes the help, from the commands themselves |
| `lists/` | All known games per system, ranked |
| `favorites/` | Games to always copy and never prune, one file per system |
| `excluded/` | Games that never come back, from `remove --keep-out` |
| `checksums/` | Lists of checksums, and what `verify` found. Not stored in git |
| `logs/` | What was moved, needed for `revert`. Not stored in git |
| `config.example.ini` | Example for your own `config.ini` |
| `folders.ini` | The folder names of each system |
| `romtop/` | The code |
| `docs/` | More about DOS games |
| `tests/` | Automatic tests |
| `.githooks/` | Runs the tests before a push |

## Tests

```bash
python3 -m unittest discover tests
```

The tests work in temporary folders. They do not use your `config.ini`, your favorites or your games.

To see which lines the tests cover, install [coverage](https://coverage.readthedocs.io) with `pip install coverage`. `.coveragerc` has the settings. The report fails below 92%:

```bash
python3 -m coverage run -m unittest discover tests
python3 -m coverage report
```

### Before a push

`.githooks/pre-push` runs the tests before each push, and stops the push if they fail. Git does not turn on hooks from a repo by itself, so do that once in every clone:

```bash
git config core.hooksPath .githooks
```

* It tests the commits you push, not the files in your folder. A change that is not committed yet does not count.
* If `coverage` is installed, it checks the 92% too.
* `git push --no-verify` pushes without the tests.
* To turn it off: `git config --unset core.hooksPath`.
