#!/usr/bin/env bash
# desc: A CSV as a dataset; the target column (default: last) is the label. Free text becomes TF-IDF word features.
# input: csv
# returns: dataset
# group: data
# opt:  -t | Target column |
# opt:  -c | Feature columns (default: all others) |
# file:  -T | Test CSV (instead of a random split)
# opt:  -v | Words kept per text column | 2000
# opt:  -f | Test fraction | 0.2
# opt:  -s | Seed | 0
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
