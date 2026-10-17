#!/bin/bash
#
# Fuzzy-find a paper in Zotero's storage with fzf and open it in the default viewer, without
# launching Zotero itself. Meant to be bound to a keyboard shortcut; when not run from a terminal,
# the script reopens itself in one.

storage=~/Documents/Zotero/storage
PATH=$PATH:~/.fzf/bin # keyboard shortcuts don't read the shell's RC file

# reopen in a full-screen terminal if launched from a keyboard shortcut
[[ -t 0 ]] || exec gnome-terminal --full-screen -- "$0"

# list documents, most recently modified first, showing only filenames (not storage keys)
cd "$storage" || exit 1
file=$(find . -mindepth 2 -maxdepth 2 -type f \
		\( -iname '*.pdf' -o -iname '*.djvu' -o -iname '*.epub' \) -printf '%T@\t%P\n' \
	| sort -rn | cut -f2- \
	| fzf --delimiter / --with-nth 2.. --prompt 'paper> ') || exit

# detach viewer so it survives the terminal closing
setsid -f xdg-open "$storage/$file" &> /dev/null
