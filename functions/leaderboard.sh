#!/usr/bin/env bash
# desc: Every *.metrics.json under a folder, ranked in one table.
# input: folder/metrics
# returns: csv
# group: models
# file:  -o | Save to
# With no folder: everything under FK_DATA, where results go.
args=("$@"); have=0
while [ $# -gt 0 ]; do case $1 in -o) shift ;; -*) ;; *) have=1 ;; esac; shift; done
[ $have = 1 ] || args+=("${FK_DATA:-$HOME/fkit-data}")
exec "$(dirname "$0")/../lib/data.py" "$0" "${args[@]}"
