# FKit

Functions for doing real work from bash, by you or by an agent. Each one takes a file, writes its
result to disk, and prints the path, so functions pipe together and the data stays out of the
agent's context. Questions of judgment go to a decision model: 2,000 items in about two seconds for half a cent.
Every run lands in a feed you can browse.

```
eval "$(~/fkit/fk env)"   # each function becomes a command
```

## Examples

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
<td><b>Sort 2,000 support messages</b><br><br>A decision model (TypeSafe's Jev) answers a yes/no question about every message, with a probability. The unsettled ones come first, for a closer read.</td>
<td><pre>
decide -q "Does the customer say
  their card is lost or stolen?" \
  messages.csv
# yes 88  no 1883  unsettled 29
# 2 s, $0.005
</pre></td>
<td><img src="docs/decide.png" width="420" alt="The run's card in the feed: four unsettled messages with their probabilities"></td>
</tr>
</table>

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

## Functions

```
data      dataset-get  text -> dataset     ds-sample           dataset -> dataset
          csv-to-ds    csv -> dataset      ds-info             dataset -> text/json
models    train        dataset -> model    evaluate            model -> json/metrics
          leaderboard  folder/metrics -> csv
          predict      model -> csv
order     shuffle      video|csv|file|folder/chunks -> same
          chunk        video|csv|file -> folder/chunks/same
judgment  decide       csv|file|folder -> csv/answers    a decision model: yes/no or a choice, with probabilities
          ask          csv|file|folder -> csv/answers    a fresh model: one line per piece
machine   activity ai-spend battery-log power-log left-running  text -> csv
video     render       folder/chunks/video -> same       reorder  folder/chunks/video -> video
          score        folder/chunks -> text/json
```

## Use

```
fk                 # list functions
fk sig             # every signature
fk verify          # test everything (seconds)
```

Needs bash and bun, plus whatever a function's body runs (uv for Python functions, ffmpeg for video).
Results go to `~/fkit-data` (`FK_DATA`), downloads to `~/.cache/fkit`. Put the `fk env` line in
`~/.zshenv` (not `.zshrc`) so agents' shells see the commands too. `decide` uses Jev when
`TYPESAFE_API_KEY` is set (or in the login Keychain); `decide -f questions.json` asks several
questions about each piece at once.

## Signatures

Each function's first lines say what it takes and returns (`# input: csv`, `# returns: dataset`),
and `fk` checks both on every run. A function can take several types (`video|csv|file`);
`returns: same` gives back what it took. When a function needs to handle something new, add the
type to its signature rather than writing a new function. Functions never overwrite their input.

## Add a function

`fk new name` starts one from `template.sh`. For a Python function, the body is one line,
`exec "$(dirname "$0")/../lib/<module>.py" "$0" "$@"`, and the module defines a function named
after the function. Modules are grouped by dependency: `data.py` (numpy, torch), `machine.py` and `pieces.py`
(standard library).

*Big Buck Bunny* © Blender Foundation, CC BY 3.0.
