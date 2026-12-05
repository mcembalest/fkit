#!/usr/bin/env bash
# desc: Processes left running longer than a time (6h, 2d) that hold a lot of memory or CPU, or keep the Mac awake.
# input: text
# returns: csv
# opt:  -m | Min memory (MB) | 1000
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
