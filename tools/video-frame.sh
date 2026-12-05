#!/usr/bin/env bash
# desc: One frame of a video as a PNG.
# input: video
# returns: image
# opt:  -t | At (sec) | 0
# file: -o | Save to
source "$(dirname "$0")/../lib/fk.sh"
t=0; out=""
while getopts "t:o:h" o; do case $o in t) t=$OPTARG ;; o) out=$OPTARG ;; *) die "usage: video-frame [-t sec] [-o out.png] video" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: video-frame [-t sec] [-o out.png] video}
[ -f "$in" ] || die "no such video: $in"
out=${out:-"${in%.*}_${t}s.png"}; fresh "$out" "$in"; tmp=$(tmpname "$out"); trap 'rm -f "$tmp"' EXIT
ffmpeg -hide_banner -loglevel error -y -ss "$t" -i "$in" -frames:v 1 "$tmp"
[ -s "$tmp" ] || die "no frame at ${t}s (is the video shorter?)"
commit "$tmp" "$out"
