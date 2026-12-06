#!/usr/bin/env bash
# desc: Claude Code spend on this Mac at API list prices over a window (24h, 7d, today).
# input: text
# from: ~/.claude
# returns: csv
# group: machine
# opt:  -b | By | project | project,model,day,hour,session
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
