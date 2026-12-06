#!/usr/bin/env bash
# desc: A random subset of a dataset; 0 keeps a whole split.
# input: dataset
# returns: dataset
# group: data
# opt:  -n | Train size | 1000
# opt:  -t | Test size | 1000
# opt:  -s | Seed | 0
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
