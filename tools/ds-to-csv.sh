#!/usr/bin/env bash
# desc: Write one split of a dataset as CSV (features, then a label column).
# input: dataset
# returns: csv
# opt:  -s | Split | test | test,train
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
