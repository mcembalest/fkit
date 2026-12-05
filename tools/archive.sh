#!/usr/bin/env bash
# desc: Zip a folder (Finder-compatible), as <folder>.zip beside it.
# input: folder
# returns: file/zip
# file: -o | Save to
source "$(dirname "$0")/../lib/fk.sh"
out=""
while getopts "o:h" o; do case $o in o) out=$OPTARG ;; *) die "usage: archive [-o out.zip] folder" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: archive [-o out.zip] folder}
[ -d "$in" ] || die "not a folder: $in"
in=${in%/}; out=${out:-"$in.zip"}; fresh "$out" "$in"; tmp=$(tmpname "$out"); trap 'rm -f "$tmp"' EXIT
ditto -c -k --sequesterRsrc --keepParent "$in" "$tmp"
commit "$tmp" "$out"
