# FKit

A personal function kit: one place for every local tool, instead of a sprawl of scripts.
Each tool is a function (F = function): one input, options, one result. Its header comments are
its whole interface, so every tool gets a command line, a GUI form and type checks for free, and
tools compose with pipes.

Goals:
- **One kit for everything local**: data, models, media, files, services, this machine. A new
  ability becomes a tool here, so it is findable (`fk`), documented by its header and composable.
- **Any language**: a tool is a header plus a body that runs anything (bash, Python, a Go or Rust
  binary). fk talks to tools only through arguments, stdout and the `output:` line.
- **Small and clear**: one tool answers one question. Wrap what FKit adds; don't put middleware
  over CLIs that already work.
- **Safe and offline**: a tool never overwrites its input, outputs appear atomically, and
  everything runs locally except downloads and service APIs.

Needs bash and bun; per tool, whatever its body runs (ffmpeg for media, uv for Python tools,
which install their own pinned environment on first use).

```
fkit/
  fk               command-line launcher: runs tools, checks their contracts, sig/check/verify
  server.ts        GUI server (bun, localhost only); runs tools through fk
  index.html       GUI page (plain HTML/CSS/JS, no build step)
  FKit.command     double-click to open the GUI
  template.sh      starting point for new tools
  tools/*.sh       one file per tool
  lib/tools.ts     reads tool signatures from their header comments (GUI, fk sig, fk check)
  lib/*.test.ts    fk verify: tool headers, types, fk's own behavior (pipes, '-', exit codes)
  lib/cli.py       the command line for Python tools: parses a tool's header (standard library)
  lib/data.py      data tools: datasets, models, tables, plots (numpy, pandas, torch, ...)
  lib/machine.py   machine tools: AI spend, battery, processes left running (standard library)
  lib/*_test.py    fk verify: the Python tools' invariants and parsers
  apps/            menu bar apps (apps/build.sh <name>): fkit = palette, usage = dashboard
  lib/fk.sh        helpers for bash tools: atomic outputs, never overwrite the input
  lib/progress.py  the one progress bar (downloads, training); `progress.py watch` for bash tools
```

## Tools

```
data      dataset-get  text -> dataset        mnist fashion-mnist cifar10 digits iris wine
                                              breast-cancer california-housing
          ds-sample ds-scale ds-pca           dataset -> dataset
          ds-info                             dataset -> text/json
          ds-preview                          dataset -> image
          ds-to-csv / csv-to-ds               dataset <-> csv
models    train  dataset -> model             linear knn forest mlp cnn (mlp/cnn: PyTorch, Apple GPU)
          evaluate  model -> json/metrics     predict  model -> csv
          plot-confusion  json/metrics -> image
          leaderboard  folder -> csv          every *.metrics.json under a folder, ranked
tables    csv-stats  csv -> text/json         csv-plot  csv -> image
media     video-frame  video -> image         video-gif  video -> image/gif
          image-resize image-convert          image -> image
          frame-shuffle shuffle-render shuffle-report submission-render
          shuffle-score  json/shuffle-run -> text/json   grade a submission: exact, adjacent, Kendall tau
files     fetch  text -> file                 checksum  file -> text
          archive  folder -> file/zip         unarchive  file/zip -> folder
services  forall-bench  text -> text
machine   ai-spend  text -> csv            Claude Code cost by project, model, day or session (fk ai-spend 7d -b day)
          battery-log  text -> csv         charge over a window, drain per hour, steepest drops
          left-running  text -> csv        big or busy processes up longer than N, and what keeps the Mac awake
```


Data, models and plots land in `~/fkit-data` (set `FK_DATA` to move it); downloads are cached in
`~/.cache/fkit`. Each derived dataset records the steps that made it, so a leaderboard row says
how its data was prepared.

```
fk dataset-get mnist | fk ds-sample -n 10000 - | fk train -a cnn -e 2 - | fk evaluate - | fk plot-confusion -
d=$(fk dataset-get california-housing); fk ds-scale "$d" | fk train -a mlp -e 15 - | fk evaluate -
fk fetch https://…/penguins.csv | fk csv-to-ds -t species - | fk train -a forest - | fk evaluate -
fk leaderboard ~/fkit-data
```

## Use

```
fk                                     # list tools
fk frame-shuffle -d 2 clip.mp4         # 2-second mp4 chunks -> clip_chunks/
fk frame-shuffle -m frame -s clip.mp4  # one png per 1s chunk, shuffled
fk gui                                 # GUI at http://localhost:4747 (Ctrl+C to stop)
```

Set `FK_PORT` to use a different port.

### forall-bench (∀-bench HTTP API)

```
fk forall-bench                                  # list runs (-s status, -p project, -n limit)
fk forall-bench -c status RUN                    # run, trials, aggregates, costs
fk forall-bench -c progress RUN                  # running trials' activity
fk forall-bench -c trial -r calls RUN/TASK/1     # trial evidence; -r export -o t.zip to download
fk forall-bench -c cancel -y RUN
fk forall-bench -c rerun -y RUN                  # rerun a finished run's infrastructure failures
fk forall-bench -c submit -y config.json         # body = the run configuration JSON
fk forall-bench -c get /api/price-list           # any GET endpoint (see /api/help)
```

Token, first found wins: `FORALL_API_TOKEN`, the macOS Keychain item `forall-api-token`
(store it with `security add-generic-password -a "$USER" -s forall-api-token -w`, which prompts
without echoing), or `~/.config/forall/token` (chmod 600). The Keychain and file also work when
the GUI is launched from Finder. `FORALL_API_URL` overrides https://benchmark.allpurpose.ai.

### frame-shuffle output (with shuffle on)

```
clip_chunks/                  shuf_00000.mp4|png …  +  clip_shuffled.mp4
clip_chunks.json              ground truth + metadata
```

`permutation` in the JSON is the ground truth: `permutation[i]` is the original
0-based position of `shuf_i`. A submission is a JSON list in the same form, scored by
`fk shuffle-score -p submission.json clip_chunks.json`. In clip mode only whole chunks are kept,
and every chunk is encoded on its own, so names, timestamps, durations and file dates carry no
trace of the true order; only `shuf_*` files should be handed to a solver.

## Compose

Every tool is a function: one input, options, one result. Its header says what it takes and what
it gives back (`# input:` and `# returns:`), and that is all the typing there is. Options may come
before or after the input; one the header doesn't list is an error, never silently ignored.

```
fk sig                                  # name  input -> returns, for every tool
fk check frame-shuffle shuffle-report   # does a | b fit? exit 0 if every step does
fk frame-shuffle -s clip.mp4 | fk shuffle-report -     # run it
```

Composition is plain Unix. When fk's stdout is a pipe, a tool that returns a path prints only that
path on stdout (its log goes to stderr), and `-` as the input reads the path from stdin. Tools
that return `text` write their data to stdout unchanged, so `fk forall-bench | jq` works.
Types are words refined with `/`: `json/shuffle-run` is a `json`; every path that isn't a folder
is a `file`; `text` is data, not a path (`text/json` is text that is JSON).

## Checks

- Every run, in the shell or the GUI, checks that its input and each returned path are the declared
  type (by kind and extension) and exits 2 if not. `fetch -> csv-to-ds` fails `fk check`, since a
  `file` isn't necessarily a `csv`, but runs when the download really is a `.csv`.
- A tool never writes over its own input, and outputs appear atomically (temp file, then rename).
- Model files are pickles: only load models fk made.
- `fk verify` (seconds): every tool's header, fk's own behavior on macOS bash 3.2 (options, pipes,
  `-`, exit codes), the data tools' invariants (train and test never share a row, ds-scale and
  ds-pca learn from the training split only, a seed fixes the result, samples have the sizes asked
  for), and that every script parses and passes shellcheck (if installed).

## Menu bar apps

```
apps/build.sh fkit      # FKit: search and run tools (⌥⌘K); drop a file on the icon for the tools that take it
apps/build.sh usage     # Usage: Claude Code spend, battery and processes left running
```

Each is `apps/<name>/main.swift` (a status item hosting a web view) plus its page. Add the .app
to Login Items to keep it.

## Add a tool

```
fk new reverse          # creates tools/reverse.sh from template.sh
```

Edit the header comments and the body. The `# desc:`, `# opt:` and `# flag:` lines
become the tool's description and GUI form automatically. Click "Reload tools" in the GUI to see it.
Print `output: <path>` at the end of a tool to enable the GUI's "Open output" button.

The body can be in any language:
- **bash**: write it in the file, as the template does.
- **Python**: one line, `exec "$(dirname "$0")/../lib/<module>.py" "$0" "$@"`, plus a function in
  that module named after the tool, taking `(input, opts)` and returning a path (or text).
  `lib/cli.py` parses the arguments from the same `# opt:` and `# flag:` lines the GUI reads, so
  the interface is written down once. Group tools into modules by their dependencies.
- **Anything else** (Go, Rust, ...): exec its binary with the arguments; it prints its result
  (or `output: <path>`) like any other tool.

Run `fk verify` after.
