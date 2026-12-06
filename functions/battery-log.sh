#!/usr/bin/env bash
# desc: Battery charge over a window (24h, 7d, today), with drain per hour.
# input: text
# from: pmset
# returns: csv
# group: machine
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
