#!/usr/bin/env bash
# desc: A proposed order scored against the true one: exact, adjacent pairs, Kendall tau.
# input: folder/chunks|json/shuffle-run
# file: -p | Order
# returns: text/json
# group: video
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
