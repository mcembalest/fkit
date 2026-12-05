#!/usr/bin/env bash
# desc: Each column's type, missing count, unique count, and numbers or top values.
# input: csv
# returns: text/json
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
