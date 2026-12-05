#!/usr/bin/env bash
# desc: What Claude Code on this Mac would cost at API list prices over a window (24h, 7d, today), from its
# desc: local transcripts. Excludes claude.ai, other machines and direct API use; not your bill.
# input: text
# returns: csv
# opt:  -b | By | project | project,model,day,hour,session
# file:  -o | Save to
exec "$(dirname "$0")/../lib/machine.py" "$0" "$@"
