#!/usr/bin/env bash
# desc: Unzip into a new folder beside the zip (never into an existing one).
# input: file/zip
# returns: folder
# dir:  -o | Into folder
source "$(dirname "$0")/../lib/fk.sh"
out=""
while getopts "o:h" o; do case $o in o) out=$OPTARG ;; *) die "usage: unarchive [-o folder] file.zip" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: unarchive [-o folder] file.zip}
[ -f "$in" ] || die "no such zip: $in"
out=${out:-"${in%.zip}"}; [ ! -e "$out" ] || die "already exists: $out"
tmp="$(dirname "$out")/.$(basename "$out").tmp$$"; trap 'rm -rf "$tmp"' EXIT
ditto -x -k "$in" "$tmp"
mv "$tmp" "$out"; echo "output: $out"
