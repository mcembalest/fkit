#!/usr/bin/env bash
# desc: A model's predictions on a test split, one row per example, as CSV.
# input: model
# returns: csv
# file:  -d | Other dataset
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
