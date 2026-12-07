#!/usr/bin/env bash
# desc: A first look at a CSV: each column's kind, gaps, distinct and common values, and numbers or text lengths.
# input: csv|parquet
# returns: json/profile
# group: tables
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
