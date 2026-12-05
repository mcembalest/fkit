#!/usr/bin/env bash
# desc: __NAME__: what it gives back, in one line.
# input: file
# returns: text
# opt:  -n | Lines | 10
#
# The header is the interface: fk, the GUI and type checks all read it.
#   input/returns  a type: file, folder, csv, video, json/metrics (refined with /), or text (a value, not a path);
#                  input may list several (video|csv|file), and "returns: same" gives back the type it took
#   opt:  -x | Label | default [| a,b,c]   an option (with choices: a toggle)
#   flag: -x | Label                       on/off
#   file: / dir: -x | Label                a path option with a Choose… button
#   from: source                           where a text-input function reads (~/.claude, web): its start on the map
#   old: what replaces it                   a function kept for old callers; off the map
# fk rejects options the header doesn't list. Print "output: <path>" when returning a path.
# The body can be any language: bash here, `exec "$(dirname "$0")/../lib/<module>.py" "$0" "$@"`, or a binary.
source "$(dirname "$0")/../lib/fk.sh"
n=10
while getopts "n:h" o; do case $o in n) n=$OPTARG ;; *) die "usage: __NAME__ [-n lines] file" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: __NAME__ [-n lines] file}
[ -f "$in" ] || die "no such file: $in"
head -n "$n" "$in"
