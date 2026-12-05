# FKit

A wallet of typed functions. Each function takes one input and returns one result, and can be
written in any language. `fk` runs them from the command line, in pipes, or from a form in the GUI.

## Examples

Compare models. Each dataset keeps the steps that made it, so the ranking shows what scaling did:

```
d=$(fk dataset-get digits)
for a in linear knn forest mlp; do fk train -a $a -e 30 "$d" | fk evaluate -; done
fk ds-scale "$d" | fk train -a knn - | fk evaluate -
fk leaderboard ~/fkit-data
```
```
dataset  prep            algo    accuracy  macro_f1  train_s
digits   scale standard  knn     0.9806    0.9804    0.49
digits   -               forest  0.9778    0.9779    0.62
digits   -               knn     0.9778    0.9778    0.5
digits   -               mlp     0.975     0.975     7.13
digits   -               linear  0.9583    0.9583    2.3
```

Turn a video into an ordering puzzle and grade an answer. `shuffle` keeps the true order beside
its output, and the same `shuffle` works on a CSV's rows or a file's lines:

```
fk chunk -n 2 talk.mp4 | fk shuffle - | fk render -    # scrambled clips, a scrambled video, the true-order video
fk score -p guess.json talk_chunks_shuffled
```
```
{"n": 4, "exact": 0.5, "adjacent": 0.3333, "kendall_tau": 0.6667}
```

A pipe that can't work is refused before anything runs:

```
$ fk check chunk leaderboard
chunk -> leaderboard: chunk returns folder/chunks/same, leaderboard takes folder/metrics
```

Drop a file on fkit in the menu bar to see everything it can become, and run any route:

![The map after dropping a CSV](docs/map.png)

## Functions

```
data      dataset-get  text -> dataset     ds-sample ds-scale  dataset -> dataset
          csv-to-ds    csv -> dataset      ds-info             dataset -> text/json
models    train        dataset -> model    evaluate            model -> json/metrics
          leaderboard  folder/metrics -> csv
          predict      model -> csv
order     shuffle      video|csv|file|folder/chunks -> same
          chunk        video|csv|file -> folder/chunks/same
tables    csv-stats    csv -> text/json    csv-plot            csv -> image
machine   ai-spend battery-log left-running  text -> csv
services  forall-bench text -> text
video     render       folder/chunks/video -> same       reorder  folder/chunks/video -> video
          score        folder/chunks -> text/json        report   folder/runs -> file/html
```

The forall-bench token comes from `FORALL_API_TOKEN`, the Keychain item `forall-api-token`, or
`~/.config/forall/token`.

## Use

```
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

Functions never overwrite their input. In a pipe, `-` takes the previous function's result:
`fk chunk -n 2 clip.mp4 | fk shuffle - | fk render -`.

## Menu bar

```
apps/build.sh fkit     # the map of every function (⌥⌘K); drop a file to see where it can go
apps/build.sh usage    # Claude Code spend, battery, processes left running
```

`fk gui` opens the same functions in a browser.

## Add a function

`fk new name` starts one from `template.sh`. For a Python function, the body is one line,
`exec "$(dirname "$0")/../lib/<module>.py" "$0" "$@"`, and the module defines a function named
after the function. Modules are grouped by dependency: `data.py` (numpy, torch), `machine.py`
(standard library).
