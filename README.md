# FKit

A wallet of typed functions. Each function takes one input and returns one result, and can be
written in any language. After `eval "$(~/fkit/fk env)"`, each one is a command you can pipe.

## Compare models as the data grows

Does a CNN beat a random forest on Fashion-MNIST? It depends on how much data it gets:

```
d=$(dataset-get fashion-mnist)
for n in 1000 10000 60000; do for a in forest cnn; do
  ds-sample -n $n -t 5000 "$d" | train -a $a -e 3 | evaluate
done; done
leaderboard
```
```
dataset        prep                    algo    accuracy  macro_f1  train_s
fashion-mnist  sample n=60000 t=5000   cnn     0.8964    0.8963    5.21
fashion-mnist  sample n=60000 t=5000   forest  0.8842    0.8842    5.89
fashion-mnist  sample n=10000 t=5000   forest  0.8532    0.8500    1.13
fashion-mnist  sample n=10000 t=5000   cnn     0.8378    0.8284    1.35
fashion-mnist  sample n=1000 t=5000    forest  0.8172    0.8133    0.64
fashion-mnist  sample n=1000 t=5000    cnn     0.6886    0.6698    0.82
```

![Accuracy by training size: the forest leads at 1,000 and 10,000 images, the CNN at 60,000](docs/models.png)

Each step passes the next a file path, so 60,000 images move through the pipe and only the
table prints. Every result records the steps that made it, which is where `prep` comes from.

## Turn a film into an ordering puzzle

One frame every 70 seconds of *Big Buck Bunny*, shuffled. `shuffle` writes the true order beside
its output, and `score` grades a guess against it:

```
chunk -m frame -n 70 bunny.mp4 | shuffle -s 7
score -p guess.json bunny_chunks_shuffled
```
```
{"n": 9, "exact": 0.7778, "adjacent": 0.75, "kendall_tau": 0.9444}
```

![Nine shuffled frames, then the same frames in the order the record restores](docs/puzzle.png)

This guess put the credits last; the film has one more shot after them. The same `shuffle`
scrambles a CSV's rows or a file's lines, and `chunk -m clip` cuts video clips in place of frames.

## See where the battery went

```
battery-log 24h
```

![Battery charge over 24 hours, with the plugged-in spans shaded](docs/battery.png)

`battery-log` reads `pmset`'s log into a CSV of time, charge and power source; plotted above.

## Functions

```
data      dataset-get  text -> dataset     ds-sample           dataset -> dataset
          csv-to-ds    csv -> dataset      ds-info             dataset -> text/json
models    train        dataset -> model    evaluate            model -> json/metrics
          leaderboard  folder/metrics -> csv
          predict      model -> csv
order     shuffle      video|csv|file|folder/chunks -> same
          chunk        video|csv|file -> folder/chunks/same
machine   ai-spend battery-log left-running  text -> csv
video     render       folder/chunks/video -> same       reorder  folder/chunks/video -> video
          score        folder/chunks -> text/json
```

## Use

```
eval "$(~/fkit/fk env)"   # put every function on PATH (add it to your shell's rc file)
fk                 # list functions
fk sig             # every signature
fk verify          # test everything (seconds)
```

Needs bash and bun, plus whatever a function's body runs (uv for Python functions, ffmpeg for video).
Results go to `~/fkit-data` (`FK_DATA`), downloads to `~/.cache/fkit`.

## Signatures

Each function has a signature, written at the top of its file:

```
# input: csv
# returns: dataset
```

`fk` checks the signature on every run, and `fk check a b c` checks that a pipe fits before you run
it. `json/metrics` is a kind of `json`, and `text` is a value you type rather than a file. A function
can take several types (`video|csv|file`), and `returns: same` means it gives back what it took.
When a function needs to handle something new, add the type to its signature instead of writing
a new function.

```
$ fk check chunk leaderboard
chunk -> leaderboard: chunk returns folder/chunks/same, leaderboard takes folder/metrics
```

Functions never overwrite their input. Given no input, a function reads it from a pipe:
`chunk -n 2 clip.mp4 | shuffle | render`. `fk env` links each function into `bin/` (run it again
after adding a function by hand); `fk <function>` also runs one.

## Menu bar

```
apps/build.sh fkit     # the map of every function (⌥⌘K); drop a file to see where it can go
```

`fk gui` opens the same functions in a browser.

## Add a function

`fk new name` starts one from `template.sh`. For a Python function, the body is one line,
`exec "$(dirname "$0")/../lib/<module>.py" "$0" "$@"`, and the module defines a function named
after the function. Modules are grouped by dependency: `data.py` (numpy, torch), `machine.py` and `pieces.py`
(standard library).

*Big Buck Bunny* © Blender Foundation, CC BY 3.0.
