# FKit

A wallet of typed functions. Each function takes one input and returns one result, and can be
written in any language. After `eval "$(~/fkit/fk env)"`, each one is a command you can pipe.

## Examples

Three examples of using fkit, each a few lines of bash. Each function hands the next a file
path, so the data stays on disk and only results print.

<table>
<tr><th>Example</th><th>Code</th><th>Result</th></tr>
<tr>
<td><b>Compare models as the data grows</b><br><br>Forest or CNN on Fashion-MNIST, at three training sizes. Each result records the steps that made it, and <code>leaderboard</code> ranks them.</td>
<td><pre>
d=$(dataset-get fashion-mnist)
for n in 1000 10000 60000; do
  for a in forest cnn; do
    ds-sample -n $n -t 5000 "$d" |
      train -a $a -e 3 | evaluate
  done
done
leaderboard
</pre></td>
<td><img src="docs/models.png" width="420" alt="Accuracy by training size: the forest leads at 1,000 and 10,000 images, the CNN at 60,000"></td>
</tr>
<tr>
<td><b>Turn a film into an ordering puzzle</b><br><br>One frame every 70 seconds of <i>Big Buck Bunny</i>, shuffled. <code>shuffle</code> keeps the true order beside its output; <code>score</code> grades a guess.</td>
<td><pre>
chunk -m frame -n 70 bunny.mp4 |
  shuffle -s 7
score -p guess.json \
  bunny_chunks_shuffled
# {"n": 9, "exact": 0.7778,
#  "adjacent": 0.75,
#  "kendall_tau": 0.9444}
</pre></td>
<td><img src="docs/puzzle.png" width="420" alt="Nine shuffled frames, then the same frames in their true order"></td>
</tr>
<tr>
<td><b>See where the battery went</b><br><br>The last 24 hours of <code>pmset</code>'s log as a CSV of time, charge and power source.</td>
<td><pre>
battery-log 24h
</pre></td>
<td><img src="docs/battery.png" width="420" alt="Battery charge over 24 hours, with the plugged-in spans shaded"></td>
</tr>
</table>

## Functions

```
data      dataset-get  text -> dataset     ds-sample           dataset -> dataset
          csv-to-ds    csv -> dataset      ds-info             dataset -> text/json
models    train        dataset -> model    evaluate            model -> json/metrics
          leaderboard  folder/metrics -> csv
          predict      model -> csv
order     shuffle      video|csv|file|folder/chunks -> same
          chunk        video|csv|file -> folder/chunks/same
machine   activity ai-spend battery-log power-log left-running  text -> csv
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

## Run feed

```
fk log             # open the feed below
fk why model.npz   # the calls that made a file, as a tree
```

Every call that returns a path is recorded, whether you ran it or an agent did. The feed lists them
newest first, each with its output in place: frames, figures, video, the top of a table. An input that
an earlier call made links back to that call. Calls from before recording began are read from Claude
Code's session transcripts. `FK_CALLS=off` records nothing.

<img src="docs/log.png" width="480">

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

## Add a function

`fk new name` starts one from `template.sh`. For a Python function, the body is one line,
`exec "$(dirname "$0")/../lib/<module>.py" "$0" "$@"`, and the module defines a function named
after the function. Modules are grouped by dependency: `data.py` (numpy, torch), `machine.py` and `pieces.py`
(standard library).

*Big Buck Bunny* © Blender Foundation, CC BY 3.0.
