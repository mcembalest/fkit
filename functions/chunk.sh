#!/usr/bin/env bash
# desc: Anything ordered, cut into pieces in order: a video every N seconds (clips or frames), a CSV every N rows, a file every N lines.
# input: video|csv|file
# returns: folder/chunks/same
# group: video
# opt:  -n | Every |
# opt:  -m | Video as | clip | clip,frame
# dir:  -o | Output folder
exec "$(dirname "$0")/../lib/pieces.py" "$0" "$@"
