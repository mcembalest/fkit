#!/usr/bin/env bash
# desc: A short stretch of a video as an animated GIF (with a palette made for that stretch).
# input: video
# returns: image/gif
# opt:  -s | Start (sec) | 0
# opt:  -d | Length (sec) | 3
# opt:  -w | Width (px) | 480
# opt:  -f | Frames per sec | 12
# file: -o | Save to
source "$(dirname "$0")/../lib/fk.sh"
s=0; d=3; w=480; fps=12; out=""
while getopts "s:d:w:f:o:h" o; do
  case $o in s) s=$OPTARG ;; d) d=$OPTARG ;; w) w=$OPTARG ;; f) fps=$OPTARG ;; o) out=$OPTARG ;;
    *) die "usage: video-gif [-s start] [-d length] [-w width] [-f fps] [-o out.gif] video" ;; esac
done
shift $((OPTIND - 1)); in=${1:?usage: video-gif [opts] video}
[ -f "$in" ] || die "no such video: $in"
out=${out:-"${in%.*}.gif"}; fresh "$out" "$in"; tmp=$(tmpname "$out"); trap 'rm -f "$tmp"' EXIT
ffmpeg -hide_banner -loglevel error -y -ss "$s" -t "$d" -i "$in" \
  -vf "fps=$fps,scale=$w:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse" "$tmp"
commit "$tmp" "$out"
