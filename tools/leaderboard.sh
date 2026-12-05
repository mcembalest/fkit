#!/usr/bin/env bash
# desc: Every *.metrics.json under a folder, ranked in one table.
# input: folder/metrics
# returns: csv
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
