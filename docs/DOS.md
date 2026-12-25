# DOS games in RomM

DOS games often fail in RomM's browser player even when the files are fine. These are the causes we found and the fixes. Everything here was tested with EmulatorJS 4.2.3, the version in RomM 5.4.1. A newer version may behave differently.

## 1. The game does not start, or the wrong program starts

**What you see:** "No executable file found", or the setup program opens in place of the game.

**Cause:** the player unpacks the zip and launches the first file it finds, even if that is a data file. A `Game.pc` folder has the same problem, because RomM sends it as one flat zip.

**Fix:** put the zip inside another zip. The player unpacks only the outer one, and DOSBox gets the whole game.

| What RomM has | Result |
|---|---|
| Zip where the first file is no program | "No executable file found" |
| Zip where the first file is a program | Runs that file, right or wrong |
| Zip inside a zip | Menu with all programs of the game |
| Zip inside a zip, with a start file | The game starts by itself |

`copy` does this for you while it copies games from the collection to RomM, and also packs games again that are in RomM in the wrong form:

```bash
python3 romtop.py --system dos copy --top 100
python3 romtop.py --system dos copy --top 100 --apply
```

To do it for any folder, without looking at the list of games:

```bash
python3 romtop.py --system dos pack /path/to/dos /path/to/dos-packed                     # preview
python3 romtop.py --system dos pack /path/to/dos /path/to/dos-packed --limit 3 --apply   # test three games
python3 romtop.py --system dos pack /path/to/dos /path/to/dos-packed --apply             # pack all
```

If a `.pc` folder has a `dosbox.bat`, the script also adds the start file `AUTOBOOT.DBP`, so the game starts without the menu. Use `--no-autostart` if you prefer the menu.

After `pack`, replace the games in RomM's `dos` folder with the packed ones yourself. Then scan the platform again. Without a start file, choose the game's `.EXE` in the menu, not `SETUP` or `INSTALL`.

### Playing with DOSBox instead

`copy --target dosbox` unzips the games to a folder, whatever form they are stored in:

```bash
python3 romtop.py --system dos copy --title "Doom" --target dosbox --dst ~/dosgames --apply
dosbox -c "mount c ~/dosgames/Doom.pc" -c "c:" -c "dosbox.bat"
```

If the game has no `dosbox.bat`, start its own program instead.

## 2. The game crashes while loading

**What you see:** the game never appears, or the page crashes. Only some games do this, and always the same ones.

**Cause:** DOSBox Pure recognizes well known games by their files, to set up controller buttons for them. In the browser version, that feature crashes. We found this with Alone in the Dark: one file with the right name and size was enough to trigger it.

**Fix:** turn the feature off in RomM's `config.yml`. If there already is an `emulatorjs:` or `settings:` section, add the lines inside it.

```yaml
emulatorjs:
  settings:
    dosbox_pure:
      dosbox_pure_auto_mapping: "false"
```

Keep the quotes around `false`. Then refresh the page with Cmd + Shift + R. If the game still crashes, try a private window, because settings saved in the browser win over this file.

## 3. The controller does nothing

Controllers do not work with DOS games in the browser player. The mapping menu saves your buttons, but the emulator never receives them. No setting we tried changed that. The keyboard works.

To play with a controller, use RetroArch with the DOSBox Pure core. Unzip the packed game once and load the zip you find inside.

## Still not working?

* The platform folder must be called `dos`. Windows 3.x and 9x games go in `win3x` and `win9x`.
* Open RomM over `https://`. The DOS emulator does not start without it.
* Turn off Console mode in RomM.
* Large CD games may not fit in the memory of the browser.
* If a game asks for something from its manual, that is its original copy protection, not an error.
