#!/usr/bin/env bash
# desc: Describe a dataset: shapes, type, task, class counts and the steps that made it.
# input: dataset
# returns: text/json
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
