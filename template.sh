#!/usr/bin/env bash
# desc: __NAME__: describe what this tool does in one line.
# input: video
# returns: video
# opt:  -o | Output file (blank = <video>___NAME__.mp4) |
# flag: -v | Verbose ffmpeg output
#
# Header lines drive both `fk` and the GUI:
#   # desc: text                          description (several lines are joined)
#   # input: video|json|file|folder|text   what the main input is (sets its Choose… dialog; default video;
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
set -euo pipefail

out=""; loglevel=warning
while getopts "o:vh" o; do
  case $o in
    o) out=$OPTARG ;;
    v) loglevel=info ;;
    *) echo "usage: __NAME__ [-o out.mp4] [-v] input.mp4" >&2; exit 1 ;;
  esac
done
shift $((OPTIND - 1))
in=${1:?usage: __NAME__ [-o out.mp4] [-v] input.mp4}
out=${out:-"${in%.*}___NAME__.mp4"}

ffmpeg -hide_banner -loglevel "$loglevel" -stats -i "$in" \
  -c copy "$out"            # <- your ffmpeg magic goes here

echo "output: $out"
