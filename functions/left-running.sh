#!/usr/bin/env bash
# desc: Processes up longer than a time (6h, 2d) that hold much memory or CPU, or keep the Mac awake.
# input: text
# from: ps
# returns: csv
# group: machine
# opt:  -m | Min memory (MB) | 1000
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
