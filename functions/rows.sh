#!/usr/bin/env bash
# desc: The rows of a CSV that meet a condition (-w "fraud > 0.7 and topic == 'transfers'"), sorted (-s col, highest first; +col lowest), with chosen columns.
# input: csv
# returns: csv
# group: tables
# opt:  -w | Where |
# opt:  -s | Sort by |
# opt:  -c | Columns |
# opt:  -n | First n rows |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
