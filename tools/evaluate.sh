#!/usr/bin/env bash
# desc: A model's score on the test split it was trained for (or another, -d).
# input: model
# returns: json/metrics
# file:  -d | Other dataset
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
