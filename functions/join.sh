#!/usr/bin/env bash
# desc: Two CSVs side by side: matched on a key column (-k), or row by row when there is none.
# input: csv|parquet
# returns: csv
# group: tables
# file:  -w | With (the other CSV)
# opt:  -k | Key column |
# opt:  -c | Columns to take (default: all) |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
