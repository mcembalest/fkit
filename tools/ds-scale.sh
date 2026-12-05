#!/usr/bin/env bash
# desc: Scale every feature, with statistics from the training split only.
# input: dataset
# returns: dataset
# opt:  -m | Method | standard | standard,minmax
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
