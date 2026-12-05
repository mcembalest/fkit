#!/usr/bin/env bash
# desc: Download a URL (https only) into ~/fkit-data/downloads, keeping its file name.
# input: text
# returns: file
# dir:  -o | Save in
source "$(dirname "$0")/../lib/fk.sh"
dir="${FK_DATA:-$HOME/fkit-data}/downloads"
while getopts "o:h" o; do case $o in o) dir=$OPTARG ;; *) die "usage: fetch [-o folder] https://..." ;; esac; done
shift $((OPTIND - 1)); url=${1:?usage: fetch [-o folder] https://...}
case $url in https://*) ;; *) die "only https:// URLs" ;; esac
name=$(basename "${url%%\?*}"); [ -n "$name" ] && [ "$name" != "/" ] || name=download
mkdir -p "$dir"; out="$dir/$name"; tmp=$(tmpname "$out"); trap 'rm -f "$tmp"' EXIT
# The size, when the server says it, makes the bar a bar rather than a spinner.
total=$(curl -fsSIL --proto '=https' --max-time 20 -A fkit "$url" 2>/dev/null |
  awk 'tolower($1)=="content-length:" {n=$2} END {gsub(/\r/,"",n); print n+0}' || echo 0)
curl -fsSL --proto '=https' --max-time 600 -A fkit -o "$tmp" "$url" & pid=$!
python3 -I "$(dirname "$0")/../lib/progress.py" watch "$tmp" "$pid" "$total" "$name" || true
wait "$pid" || die "download failed: $url"
commit "$tmp" "$out"
