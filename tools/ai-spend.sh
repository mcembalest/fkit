#!/usr/bin/env bash
# desc: What Claude Code cost over a window (24h, 7d, today), at API list prices, from its local transcripts.
# input: text
# returns: csv
# opt:  -b | By | project | project,model,day,hour,session
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
