#!/usr/bin/env bash
# desc: Battery charge over a window (24h, 7d, today) from the macOS power log, with drain per hour on battery.
# input: text
# returns: csv
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
