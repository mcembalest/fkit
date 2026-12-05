#!/usr/bin/env bash
# desc: Convert an image to another format.
# input: image
# returns: image
# opt:  -f | Format | png | png,jpeg,heic,tiff
# file: -o | Save to
source "$(dirname "$0")/../lib/fk.sh"
f=png; out=""
while getopts "f:o:h" o; do case $o in f) f=$OPTARG ;; o) out=$OPTARG ;; *) die "usage: image-convert [-f png|jpeg|heic|tiff] [-o out] image" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: image-convert [-f format] [-o out] image}
[ -f "$in" ] || die "no such image: $in"
case $f in png|jpeg|heic|tiff) ;; *) die "format must be png, jpeg, heic or tiff" ;; esac
ext=$f; [ "$f" = jpeg ] && ext=jpg
out=${out:-"${in%.*}.$ext"}; fresh "$out" "$in"; tmp=$(tmpname "$out"); trap 'rm -f "$tmp"' EXIT
sips -s format "$f" "$in" --out "$tmp" >/dev/null
commit "$tmp" "$out"
