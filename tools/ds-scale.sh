#!/usr/bin/env bash
# desc: Every feature scaled with statistics from the training split.
# input: dataset
# returns: dataset
# opt:  -m | Method | standard | standard,minmax
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
