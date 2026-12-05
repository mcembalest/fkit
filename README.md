# FKit

A wallet of typed functions. Each tool takes one input and returns one result, and its header
comments are its whole interface: `fk` reads them to give every tool a command line, a GUI form,
type checks and pipes. A tool's body can be any language.

```
fk                                   # list tools
fk sig                               # every tool as  input -> returns
fk csv-to-ds -t species penguins.csv | fk train -a forest - | fk evaluate -
fk check csv-to-ds train evaluate    # do the types line up?
fk verify                            # headers, types, fk itself, the tools' tests (seconds)
```

Needs bash and bun, plus whatever a tool's body runs (uv for Python tools, ffmpeg for video).
Results go to `~/fkit-data` (`FK_DATA`), downloads to `~/.cache/fkit`.

## Tools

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

## Types

A type is a word, refined with `/`: `json/metrics` is a `json`, every path that isn't a folder is a
`file`, and `text` is a value rather than a path. Every run checks its input and output against
the header and exits 2 on a mismatch. Tools never overwrite their input, and outputs appear
atomically.

A tool may take several types (`video|csv|file`), and `returns: same` gives back the type it was
given: `shuffle` scrambles anything ordered and keeps it what it was. Functions grow this way: when
a new use comes up, teach the existing function the new type instead of adding a sibling tool.

In a pipe, a tool that returns a path prints only the path, and `-` reads the input from stdin:
`fk chunk -n 2 clip.mp4 | fk shuffle - | fk shuffle-render -`.

## Menu bar

```
apps/build.sh fkit     # the map of every tool (⌥⌘K); drop a file to see where it can go
apps/build.sh usage    # Claude Code spend, battery, processes left running
```

`fk gui` opens the same tools in a browser.

## Add a tool

`fk new name` copies `template.sh`, whose header shows the format. For a Python tool, the body is
one line, `exec "$(dirname "$0")/../lib/<module>.py" "$0" "$@"`, and the module defines a function
named after the tool. Modules are grouped by dependency: `data.py` (numpy, torch), `machine.py`
(standard library).
