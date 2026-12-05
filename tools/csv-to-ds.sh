#!/usr/bin/env bash
# desc: Turn a CSV into a dataset: the target column (default: last) becomes the label; text
# desc: columns are one-hot encoded; few distinct values = classification, otherwise regression.
# input: csv
# returns: dataset
# opt:  -t | Target column |
# opt:  -f | Test fraction | 0.2
# opt:  -s | Seed | 0
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
