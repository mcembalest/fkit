#!/usr/bin/env bash
# desc: A CSV as a dataset; the target column (default: last) is the label.
# input: csv
# returns: dataset
# opt:  -t | Target column |
# opt:  -f | Test fraction | 0.2
# opt:  -s | Seed | 0
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
