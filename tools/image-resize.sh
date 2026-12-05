#!/usr/bin/env bash
# desc: Shrink an image so its longer side is at most the given size (keeps the aspect ratio).
# input: image
# returns: image
# opt:  -w | Max size (px) | 1024
# file: -o | Save to
source "$(dirname "$0")/../lib/fk.sh"
w=1024; out=""
while getopts "w:o:h" o; do case $o in w) w=$OPTARG ;; o) out=$OPTARG ;; *) die "usage: image-resize [-w px] [-o out] image" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: image-resize [-w px] [-o out] image}
[ -f "$in" ] || die "no such image: $in"
out=${out:-"${in%.*}_${w}.${in##*.}"}; fresh "$out" "$in"; tmp=$(tmpname "$out"); trap 'rm -f "$tmp"' EXIT
sips -Z "$w" "$in" --out "$tmp" >/dev/null
commit "$tmp" "$out"
