#!/usr/bin/env bash
# desc: A model's score on the test split it was trained for (or another, -d); or a CSV of answers scored against a truth column (-t, -p).
# input: model|csv
# returns: json/metrics
# group: models
# file:  -d | Other dataset
# opt:  -t | Truth column (CSV) |
# opt:  -p | Answer column (CSV) | answer
# opt:  -n | Name in the leaderboard (CSV) |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
