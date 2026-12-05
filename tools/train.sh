#!/usr/bin/env bash
# desc: Train a model on a dataset. linear = logistic/ridge regression; knn; forest = random forest;
# desc: mlp and cnn are small PyTorch nets (Apple GPU when available; cnn needs images).
# input: dataset
# returns: model
# opt:  -a | Algorithm | linear | linear,knn,forest,mlp,cnn
# opt:  -e | Epochs | 5
# opt:  -k | Neighbours | 5
# opt:  -s | Seed | 0
# file:  -o | Save to
exec "$(dirname "$0")/../lib/data.py" "$0" "$@"
