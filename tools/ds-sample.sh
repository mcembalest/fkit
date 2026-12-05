#!/usr/bin/env bash
# desc: Random subset of a dataset (for quick experiments). 0 keeps a whole split.
# input: dataset
# returns: dataset
# opt:  -n | Train size | 1000
# opt:  -t | Test size | 1000
# opt:  -s | Seed | 0
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
