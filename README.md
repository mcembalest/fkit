# FKit

A wallet of typed functions. Each function takes one input and returns one result, and can be
written in any language. `fk` runs them from the command line, in pipes, or from a form in the GUI.

```
fk                                   # list functions
fk sig                               # every signature
fk csv-to-ds -t species penguins.csv | fk train -a forest - | fk evaluate -
fk check csv-to-ds train evaluate    # does this pipe fit?
fk verify                            # test everything (seconds)
```

Needs bash and bun, plus whatever a function's body runs (uv for Python functions, ffmpeg for video).
Results go to `~/fkit-data` (`FK_DATA`), downloads to `~/.cache/fkit`.

## Functions

```
data      dataset-get  text -> dataset     ds-sample ds-scale  dataset -> dataset
          csv-to-ds    csv -> dataset      ds-info             dataset -> text/json
models    train        dataset -> model    evaluate            model -> json/metrics
          leaderboard  folder/metrics -> csv
          predict      model -> csv
order     shuffle      video|csv|file|folder/chunks -> same
          chunk        video|csv|file -> folder/chunks
tables    csv-stats    csv -> text/json    csv-plot            csv -> image
machine   ai-spend battery-log left-running  text -> csv
services  forall-bench text -> text
video     shuffle-render shuffle-score submission-render shuffle-report   (frame-shuffle: until Dec 9)
```

The forall-bench token comes from `FORALL_API_TOKEN`, the Keychain item `forall-api-token`, or
`~/.config/forall/token`.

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
`fk chunk -n 2 clip.mp4 | fk shuffle - | fk shuffle-render -`.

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
