#!/usr/bin/env bash
# desc: A table summarized by group: one row per value of the -g columns (none: one row), with aggregates (-a "n=count, pass=mean(passed), rho=spearman(x,y)"; true/false counts as 1/0). -p turns one key's values into columns (task × run, wide) for paired comparisons; -e adds columns first ("ratio = gpt / claude").
# input: csv|parquet
# returns: csv
# group: tables
# opt:  -g | Group by (columns) |
# opt:  -a | Aggregates (count mean median sum min max std ci95 nunique first last corr spearman) | count
# opt:  -p | Pivot: this key's values become columns |
# opt:  -e | New columns first |
# opt:  -w | Where (before grouping) |
# opt:  -s | Sort by |
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
