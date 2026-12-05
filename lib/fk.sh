# shellcheck shell=bash
# Shared helpers for bash functions: source "$(dirname "$0")/../lib/fk.sh"
# Every function keeps the same safety rules: it never writes over its input, and outputs
# appear atomically (written to a temp name, then renamed), so a reader never sees half a file.
set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }

# abs PATH: absolute form of a path whose parent exists
abs() { (cd "$(dirname "$1")" && printf '%s/%s\n' "$(pwd -P)" "$(basename "$1")"); }

# fresh OUT IN: refuse when OUT is IN; make OUT's folder
fresh() {
  mkdir -p "$(dirname "$1")"
  [ ! -e "$2" ] || [ "$(abs "$1")" != "$(abs "$2")" ] || die "refusing to overwrite the input: $1"
}

# tmpname OUT: a temp path beside OUT with the same extension (fns pick formats by extension)
tmpname() { local d b; d=$(dirname "$1"); b=$(basename "$1"); printf '%s/.%s.tmp%s.%s\n' "$d" "${b%.*}" "$$" "${b##*.}"; }

# commit TMP OUT: move a finished temp file into place and report it
commit() { mv -f "$1" "$2"; echo "output: $2"; }
