#!/usr/bin/env bash
# desc: A classic dataset with its train/test split: mnist, fashion-mnist, cifar10, digits, iris, wine, breast-cancer, california-housing.
# input: text
# from: web
# returns: dataset
# group: data
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
