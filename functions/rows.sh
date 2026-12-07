#!/usr/bin/env bash
# desc: The rows of a table that meet a condition (-w "fraud > 0.7 and topic == 'transfers'"), sorted (-s col, highest first; +col lowest), with chosen columns and computed ones (-e "gap = b - a").
# input: csv|parquet
# returns: csv
# group: tables
# opt:  -e | New columns |
# opt:  -w | Where |
# opt:  -s | Sort by |
# opt:  -c | Columns |
# opt:  -n | First n rows |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
