#!/usr/bin/env bash
# desc: Collect every *.metrics.json under a folder into one ranked table (leaderboard.csv).
# input: folder
# returns: csv
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
