#!/usr/bin/env bash
# desc: What Activity Monitor shows, grouped by app (helpers count toward their app): CPU, memory, energy, GPU, disk, network. "now" for a reading; a window (24h, 7d) for each app's average over the readings taken.
# input: text
# from: top, nettop, ioreg, libproc
# returns: csv
# group: machine
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
