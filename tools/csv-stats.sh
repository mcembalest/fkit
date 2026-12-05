#!/usr/bin/env bash
# desc: Summary of each column of a CSV: type, missing, unique, and numbers or top values.
# input: csv
# returns: text/json
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
