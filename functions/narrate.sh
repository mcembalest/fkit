#!/usr/bin/env bash
# desc: A narrated video from a script: one line per slide, "picture.png | what to say" (or "| words" for words alone); spoken by macOS say, captioned.
# input: file
# from: say, ffmpeg
# returns: video
# group: video
# opt:  -v | Voice (say -v '?'; default: the system voice) |
# opt:  -r | Words per minute | 180
# file:  -o | Save to
exec "$(dirname "$0")/../lib/media.py" "$0" "$@"
