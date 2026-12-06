#!/usr/bin/env bash
# desc: Which processes used the most power over a window (24h, 7d, today): top's energy impact, sampled each run.
# input: text
# from: top
# returns: csv
# group: machine
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
