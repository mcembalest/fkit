# FKit

**A typed record of everything agents do on a machine, and the functions that grow from it.**

Agents work by writing code: Bash in Claude Code and Codex, [Code Mode](https://blog.cloudflare.com/code-mode/) for
tools. FKit reads each block of code an agent runs (from Claude Code's transcripts) as a function application, typed
by what it read and what it made (`csv -> image`), and records who ran it, when and on what; its own functions also
record what they cost. From that record, every agent on the machine gets:

- **Reuse.** The same call on the same inputs returns its earlier output, or waits for the copy already running.
- **Provenance.** Which call or block made a file, and from what.
- **Awareness.** What other agents are running now.
- **A growing kit.** A script an agent wrote and ran again becomes a typed function any agent can call.
- **Less context.** Typed functions compose in one block, so what passes between them stays out of the model's
  context. On the same job, an agent calling one function per turn read 1.9M input tokens; one composing them in a
  block read 0.4M ([details](examples/banking77/#one-block-or-many)).

macOS.

```
git clone https://github.com/mcembalest/fkit ~/fkit
~/fkit/fk env > /dev/null                                   # link each function into ~/fkit/bin
echo 'export PATH="$HOME/fkit/bin:$PATH"' >> ~/.zshenv     # agents' shells read .zshenv
```

## Use

```
$ fk
data      csv-to-ds     csv -> dataset
tables    chart         csv|json/metrics -> image
          rows          csv|parquet -> csv
models    train         dataset -> model
judgment  decide        csv|folder/chunks|file -> csv/answers
video     narrate       file -> video
…

$ train -a mlp -e 300 runs/n0.npz            # a second agent, same call
waiting: the same call is running (afe9 inbox, started 4s ago)
reused: the same call ran 1s ago, afe9 inbox (--fresh runs it again)
runs/n0.mlp.model

$ fk why train.decide.png
train.decide.png  ←  chart -x topic -y urgent,fraud -a mean
└─ train.decide.csv  ←  decide -s text -f triage.json -b 160
   └─ train.csv

$ chart story.mp4
fk: contract broken: input story.mp4 is not a csv|json/metrics
```

| Command | |
|---|---|
| `NAME -h` | what a function does, its options |
| `fk log` | what ran: by whom, on what, what it made, what it cost (`--running`, `--since 1h`, `--fn NAME`) |
| `fk feed` | the log as a page, each output in place |
| `fk why PATH` | the calls, or blocks of code, that made a file |
| `fk blocks`, `fk block ID` | every block of code agents ran, typed by what it read and made |
| `fk scripts`, `fk keep SCRIPT NAME` | scripts agents wrote and ran again; make one a function |
| `fk new NAME` | write a function (`fk sig`, `fk check`, `fk verify`, `fk env`) |

A function is a script with a typed header:

```
#!/usr/bin/env bash
# desc: The first lines of a file.
# input: file
# returns: text
# group: tables
# opt:  -n | Lines | 10
```

## Examples

- [Banking77](examples/banking77/): triage 10,003 support messages with a decision model, train 16 models, and
  narrate the results as a video.
- [The log and blocks](examples/log.md): calls, reuse, provenance, and every block of code an agent ran.
