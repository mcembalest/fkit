#!/usr/bin/env bash
# desc: Download a famous dataset (once; cached in ~/.cache/fkit) as ~/fkit-data/<name>.npz with its train/test split:
# desc: mnist, fashion-mnist, cifar10, digits, iris, wine, breast-cancer, california-housing.
# input: text
# returns: dataset
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
