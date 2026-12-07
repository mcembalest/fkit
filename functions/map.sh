#!/usr/bin/env bash
# desc: A command run on every file of a folder, in parallel, one row per file (-c "python measure.py {}"; {} is the file, or with no {} it arrives on stdin). A JSON line printed becomes columns, other output an `out` column. Cached per file by its content and the command (a script it names counts by content, and so do -d files or folders), so a rerun runs only new or changed files. A failing file is a row with its error; the rest go on.
# input: folder
# returns: csv
# group: tables
# opt:  -c | Command |
# opt:  -g | Files to take (glob; **/ goes into subfolders) | *
# opt:  -d | Also depends on: files or folders whose content joins the key (code the command imports) |
# opt:  -j | Files at once (default: one per core) |
# opt:  -t | Seconds before a file times out |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/mapper.py" "$0" "$@"
