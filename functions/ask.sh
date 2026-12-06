#!/usr/bin/env bash
# desc: A fresh model reads each piece and answers a question in one line; a CSV of answers.
# input: csv|folder/chunks|file
# returns: csv/answers
# group: judgment
# opt:  -q | Question |
# opt:  -s | Columns to read (CSV; default all but id) |
# opt:  -b | Pieces per call | 20
# file: -o | Save to
exec "$(dirname "$0")/../lib/judge.py" "$0" "$@"
