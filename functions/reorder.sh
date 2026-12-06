#!/usr/bin/env bash
# desc: Chunks played in a proposed order, with audio to match.
# input: folder/chunks/video|json/shuffle-run
# file:  -p | Order
# file:  -o | Output mp4
# returns: video
# group: video
set -euo pipefail
usage() { echo "usage: reorder -p order.json [-o out.mp4] run.json" >&2; exit 1; }
sub=""; out=""
while getopts "p:o:h" opt; do
  case $opt in
    p) sub=$OPTARG ;;
    o) out=$OPTARG ;;
    *) usage ;;
  esac
done
shift $((OPTIND - 1))
[ $# -eq 1 ] && [ -n "$sub" ] || usage
if [ -d "$1" ]; then set -- "${1%/}.json" "${@:2}"; fi       # a shuffled folder: its order sits beside it
[ -f "$1" ] || { echo "error: no such file: $1" >&2; exit 1; }
[ -f "$sub" ] || { echo "error: no such file: $sub" >&2; exit 1; }
exec python3 -I "$(cd "$(dirname "$0")/.." && pwd)/lib/submission_render.py" "$1" "$sub" "$out"
