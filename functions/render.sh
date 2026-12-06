#!/usr/bin/env bash
# desc: A chunk run's two videos, rebuilt: the scrambled order and the true order.
# input: folder/chunks/video|json/shuffle-run
# returns: same
# group: video
set -euo pipefail
[ $# -eq 1 ] || { echo "usage: render run.json" >&2; exit 1; }
if [ -d "$1" ]; then set -- "${1%/}.json" "${@:2}"; fi       # a shuffled folder: its order sits beside it
[ -f "$1" ] || { echo "error: no such file: $1" >&2; exit 1; }
exec python3 -I "$(cd "$(dirname "$0")/.." && pwd)/lib/shuffle_render.py" "$1"
