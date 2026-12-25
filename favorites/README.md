# Favorites

Games you want no matter what. `copy` always takes them, also when they are not in the top you ask for, and `prune` never moves them out.

There is one file per system, with one title per line:

```bash
python3 romtop.py --system psx favorites add "Hugo 2"      # makes favorites/psx.txt
```

You can also edit the files yourself. Other names of the same game can follow after `|`, but for games on the list that is not needed.
