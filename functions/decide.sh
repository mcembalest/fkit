#!/usr/bin/env bash
# desc: A decision model answers typed questions about each piece (yes/no probabilities, or choices); a CSV, one column per question.
# input: csv|folder/chunks|file
# returns: csv/answers
# group: judgment
# file: -f | Questions (JSON, TypeSafe format)
# opt:  -q | Question |
# opt:  -y | Yes means |
# opt:  -n | No means |
# opt:  -c | Choices, comma-separated (none: yes/no) |
# opt:  -s | Columns to read (CSV; default all but id) |
# opt:  -m | Model | auto | auto,jev,gemini,luna,claude
# opt:  -b | Pieces per call (jev, gemini, claude; 1 = a call per piece) | 40
# file: -o | Save to
exec "$(dirname "$0")/../lib/judge.py" "$0" "$@"
