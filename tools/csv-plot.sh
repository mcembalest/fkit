#!/usr/bin/env bash
# desc: Plot a CSV: histograms of every numeric column, or one chart of the columns you name.
# input: csv
# returns: image
# opt:  -k | Kind | hist | hist,scatter,line,bar
# opt:  -x | X column |
# opt:  -y | Y column |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
