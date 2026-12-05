#!/usr/bin/env bash
# desc: Picture of a dataset: a labelled grid of images, or a 2-D scatter for tables.
# input: dataset
# returns: image
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
