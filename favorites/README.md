# Favorites

Games you want no matter what. `copy` always takes them, also when they are not in the top you ask for, and `prune` never moves them out.

There is one file per system, with one title per line:

```bash
python3 romtop.py --system psx favorites add "Hugo 2"      # makes favorites/psx.txt
```

The files that come with the repo have two parts: the series that belong to the system, and its puzzle games. The first part is a selection made by hand. The second comes from the genres in the libretro database, reviews and sales data, plus known puzzle series, without the games that only got that label by mistake. Switch and DOS have only the known puzzle games, because there are thousands of small ones.

You can also edit the files yourself. Other names of the same game can follow after `|`, but for games on the list that is not needed.
