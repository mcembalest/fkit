#!/usr/bin/env bash
# desc: Checksum of a file (prints the hex digest).
# input: file
# returns: text
# opt:  -a | Algorithm | sha256 | sha256,sha1,md5
source "$(dirname "$0")/../lib/fk.sh"
a=sha256
while getopts "a:h" o; do case $o in a) a=$OPTARG ;; *) die "usage: checksum [-a sha256|sha1|md5] file" ;; esac; done
shift $((OPTIND - 1)); in=${1:?usage: checksum [-a algorithm] file}
[ -f "$in" ] || die "no such file: $in"
case $a in
  sha256) shasum -a 256 "$in" | cut -d' ' -f1 ;;
  sha1)   shasum -a 1 "$in" | cut -d' ' -f1 ;;
  md5)    md5 -q "$in" ;;
  *) die "algorithm must be sha256, sha1 or md5" ;;
esac
