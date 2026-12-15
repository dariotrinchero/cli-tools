# Command Line Tools

Some basic command line tools, mostly in Python 3, which automate tasks I frequently find myself
performing.

## Overview

Scripts range from highly specific in utility (such as `appa-yip-yip.py`) to fairly broad (such as
`pdftools.py`). Certain script functionality is little but a wrapper for a pre-existing command line
utility like `qpdf`; in such cases, the script is designed to simplify the syntax and make the use
of these tools more convenient and intuitive for whatever highly-specific application I require.

### Description of Scripts

* `appa-yip-yip.py` - interactive app which copies combination of random & recent `.mp3` tracks
  from top level of `~/Music` onto USB drive (automatically detected), replacing all files on the
  drive; this is to keep a fresh rotating sample of a large music library available for playback
  on the go (having been made for the *Toyota Yaris* sound-system, the script groups files into
  directories of 255 each, as the sound-system cannot read larger directories); selection can be
  reviewed before writing, with recent tracks excluded, random tracks swapped or redrawn, and the
  number of each adjusted; files matching any regex patterns in `~/Music/.appa-nope-nope` are
  ignored
* `ergo.py` - made to assist with card game, *Ergo*; outputs a list of atomic proposition which are
  (dis)proven by a given list of premises (propositional logic sentences)
* `shortcut.py` - creates cross-platform, browser independent internet shortcut for a URL, based on
  a .html file, with options to retrieve URL from clipboard, and to use (sanitised) webpage title
  for shortcut name
* `pdftools.py` - extract, interleave or rotate pages of PDFs, or find and replace text in a PDF
* `pomo.py` - terminal pomodoro timer with a big countdown, short and long breaks, and desktop
  notifications via `notify-send`; also works as a one-off countdown (e.g. `pomo.py 10m`)
* `pwned.py` - query
  [HaveIBeenPwned](https://haveibeenpwned.com/API/v2#SearchingPwnedPasswordsByRange) API to check
  whether a given password has been leaked in a data breach
* `repos.sh` - output summary of status of a number of git repos, all assumed to reside in
  `~/Projects`
* `scan-music.py` - scan `~/Music` for files that deviate from `[artist] - [title] - [album].mp3`
  naming convention
* `twoey.py` - interactive terminal reader for YouTube subscriptions, fetched from each channel's
  RSS feed (no account or API key needed); new videos are listed newest first and marked watched
  once opened, channels whose feeds failed to fetch are flagged, and channels can be subscribed to
  by pasting any link to a channel, video or playlist; subscriptions are kept in `~/.twoey-urls`,
  one per line, which is fine to edit by hand
* `wikly.py` - interactive terminal reader for the past week of news from Wikipedia's
  'current events' portal
* `zotfzf.sh` - fuzzy-find a paper in Zotero's storage (`~/Documents/Zotero/storage`) with `fzf`
  and open it in the default viewer, without launching Zotero itself; meant to be bound to a
  keyboard shortcut, reopening itself in a full-screen terminal when not run from one

### Running the Scripts

Each script begins with an appropriate shebang, allowing it to be executed directly, for instance
with `./scriptname.py` in place of `python3 scriptname.py`.

For maximum convenience, it is recommended to place the desired scripts in a folder linked by the
`$PATH` environment variable. That is, if the scripts are in `~/scripts`, then the following line
may be added to the shell's RC file, to allow scripts to be executed by name from a terminal open 
in any directory:
```bash
export PATH=$PATH:~/scripts
```

## Documentation

Each script in general takes positional command line arguments, as well as optional arguments and
flags. Argument parsing is done in Python using the `argparse` module, and all arguments are
thoroughly documented. To view detailed help, simply execute a script with the `-h` or `--help`
flag.

The exceptions are the interactive terminal apps, `appa-yip-yip.py`, `twoey.py` and `wikly.py`,
which take no arguments; these are instead configured by editing the config block at the top of
the script, and list their key bindings on screen.

## Prerequisites

* `pdftools.py` requires command line tool [QPDF](http://qpdf.sourceforge.net/)
* `appa-yip-yip.py` requires command line tool `lsblk` (part of `util-linux`) to detect USB drive,
  so is Linux only
* `twoey.py` uses `xdg-open` (or `open` on macOS) to open videos, and `wl-copy`/`wl-paste`,
  `xclip`, `xsel` or `pbcopy`/`pbpaste` to copy links and to fill in a pasted link when
  subscribing; subscriptions can still be read and managed without these
* `wikly.py` uses `xdg-open` (or `open` on macOS) to open links, and `wl-copy`, `xclip`, `xsel` or
  `pbcopy` to copy headlines to clipboard; news can still be read without these
* `zotfzf.sh` requires command line tool [fzf](https://github.com/junegunn/fzf), and uses
  `gnome-terminal` and `xdg-open`, so is Linux only

## Contributing

Pull requests are welcome - in fact, encouraged.
