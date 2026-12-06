#!/usr/bin/env bash
# desc: A model trained on a dataset: linear, knn, forest, or small PyTorch mlp and cnn.
# input: dataset
# returns: model
# group: models
# opt:  -a | Algorithm | linear | linear,knn,forest,mlp,cnn
# opt:  -e | Epochs | 5
# opt:  -k | Neighbours | 5
# opt:  -s | Seed | 0
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
