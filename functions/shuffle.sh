#!/usr/bin/env bash
# desc: Anything ordered, scrambled, as the same type: a chunks folder's files, a video's seconds, a CSV's rows, a file's lines. The true order goes to <output>.json.
# input: folder/chunks|video|csv|file
# returns: same
# group: video
# opt:  -s | Seed |
# opt:  -n | Video piece (sec) | 1
# file: -o | Save to
exec "$(dirname "$0")/../lib/pieces.py" "$0" "$@"
