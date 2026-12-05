#!/usr/bin/env bash
# desc: A decision model picks one of the given choices for each piece; a CSV of answers.
# input: csv|folder/chunks|file
# returns: csv/answers
# opt:  -q | Question |
# opt:  -c | Choices, comma-separated |
# opt:  -m | Model | auto | auto,jev,luna,claude
# opt:  -b | Pieces per call (claude) | 40
# file: -o | Save to
exec "$(dirname "$0")/../lib/judge.py" "$0" "$@"
