#!/usr/bin/env bash
# desc: __NAME__: describe what this tool does in one line.
# input: file
# returns: text
# opt:  -n | Lines | 10
#
# Header lines drive both `fk` and the GUI:
#   # desc: text                          description (several lines are joined)
#   # input: video|json|file|folder|text   what the main input is (sets its Choose… dialog; default video, so always set it;
#                                         text = a plain typed value, no Choose… button)
#   # returns: video|json|file|folder|text what the tool gives back: the path on its "output:" line,
#                                         or text = data written to stdout (text/json if it is JSON).
#                                         Refine a type with "/": json/shuffle-run is a json;
#                                         every non-folder path is a file.
#                                         `fk check a b` uses input/returns to check a | b fits.
#   # opt:  -x | label | default          option that takes a value
#                                         (numeric default -> small number box;
#                                          "Every (sec)" shows "sec" after the box)
#   # opt:  -x | label | default | a,b,c  pick one of a fixed set (segmented toggle)
#   # dir:  -x | label                    folder path, with a Choose… button
#   # file: -x | label                    file path, with a Choose… button
#   # flag: -x | label                    on/off switch
# Keep labels short: the GUI lays every option out on one compact row.
# The header lists every option: fk rejects any other, and passes the rest to the tool as
# `options... input`, so getopts sees them all whatever order they were typed in.
# Print "output: <path>" at the end and the GUI's "Open output" button will reveal it.
# The body can be any program: bash here, or `exec "$(dirname "$0")/../lib/<x>.py" "$0" "$@"` for
# Python (see lib/cli.py), or exec a compiled binary (Go, Rust, ...) that reads the same arguments.
source "$(dirname "$0")/../lib/fk.sh"
n=10
while getopts "n:h" o; do case $o in n) n=$OPTARG ;; *) die "usage: __NAME__ [-n lines] file" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: __NAME__ [-n lines] file}
[ -f "$in" ] || die "no such file: $in"
head -n "$n" "$in"          # <- what the tool does
