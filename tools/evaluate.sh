#!/usr/bin/env bash
# desc: Score a model on the test split of the dataset it was trained on (or another, -d).
# input: model
# returns: json/metrics
# file:  -d | Other dataset
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
