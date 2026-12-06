#!/usr/bin/env bash
# desc: A picture of a table: bars or lines, grouped and aggregated if asked (-a mean, sum, count); a model's metrics as its most common mistakes.
# input: csv|json/metrics
# returns: image
# group: tables
# opt:  -x | X column (default: first) |
# opt:  -y | Y column(s) |
# opt:  -g | Series column |
# opt:  -a | Aggregate | | mean,sum,count,max,min
# opt:  -k | Kind | auto | auto,bar,line
# opt:  -n | Mistakes to show | 10
# opt:  -t | Title |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
