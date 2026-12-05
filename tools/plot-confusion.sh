#!/usr/bin/env bash
# desc: Confusion-matrix picture from classification metrics.
# input: json/metrics
# returns: image
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
