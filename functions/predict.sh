#!/usr/bin/env bash
# desc: A model's predictions on its test split, one row per example.
# input: model
# returns: csv
# group: models
# file:  -d | Other dataset
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
