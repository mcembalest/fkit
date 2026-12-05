#!/usr/bin/env bash
# desc: Shapes, task, class counts and the steps that made a dataset.
# input: dataset
# returns: text/json
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
