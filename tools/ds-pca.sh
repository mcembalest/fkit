#!/usr/bin/env bash
# desc: Reduce a dataset to its top principal components (fit on the training split).
# input: dataset
# returns: dataset
# opt:  -k | Components | 50
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
