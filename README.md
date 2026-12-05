# FKit

Functions for doing real work from bash, by you or by an agent. Each one takes a file, writes its
result to disk, and prints the path, so functions pipe together and the data stays out of the
agent's context. Questions of judgment go to a decision model: 10,000 messages, four questions
each, in 12 seconds for 20 cents. Every run lands in a feed you can browse.

```
eval "$(~/fkit/fk env)"   # each function becomes a command
```

## Examples

Three steps on one bank's support inbox: the 13,083 customer messages of Banking77, each labelled
by a person with one of 77 intents. The labels let every number below be checked. All three
together cost 40 cents of decision-model calls and about two minutes.

<table>
<tr><th width="50%">Code</th><th>Result</th></tr>
<tr><td colspan="2"><b>1. Triage the inbox.</b> A decision model answers four questions about every message (<a href="docs/examples/triage.json">triage.json</a>): its topic, and whether it is urgent, fraud, or frustrated. Then a chart, and the fraud queue.</td></tr>
<tr>
<td><pre>
u=https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data
curl -sLO "$u/{train,test}.csv"
profile train.csv
decide -s text -f triage.json -b 160 train.csv
chart -x topic -y urgent,fraud -a mean train.decide.csv
rows -w "fraud > 0.7" -s fraud train.decide.csv
# 10,003 messages in 12 s for $0.20.
# 534 flagged as fraud: by the human labels,
# 96% are fraud, and they hold 86% of it.
</pre></td>
<td><img src="docs/triage.png" alt="Mean probability of urgent and fraud by topic: refunds and disputes, and cash and ATMs, lead"></td>
</tr>
<tr><td colspan="2"><b>2. Train a suite of models</b> to route each message to one of the 77 intents: four kinds of model at four training sizes, on the official test split. The decision model answers the same test messages with no training, as a reference.</td></tr>
<tr>
<td><pre>
ds=$(csv-to-ds -t category -c text -T test.csv train.csv)
for n in 300 1000 3000 0; do
  s=$(ds-sample -n $n -t 0 -o runs/n$n.npz $ds)
  for a in linear knn forest mlp; do
    train -a $a -e 10 $s | evaluate
  done
done
intents=$(jq -r '.columns.category.values|keys|join(",")' \
  train.profile.json)
decide -s text -c "$intents" -o runs/jev.csv \
  -q "Which of these does the customer want help with?" test.csv
evaluate -t category -n jev runs/jev.csv
leaderboard runs
chart -x n_train -y accuracy -g algo runs/leaderboard.csv
# 16 models in 32 s. Untrained, the decision model
# gets 84%; a model needs all 10,003 labels to match.
</pre></td>
<td><img src="docs/learning.png" alt="Accuracy by number of labelled examples for four models, rising to meet the decision model's 84% line at 10,003"></td>
</tr>
<tr><td colspan="2"><b>3. Explain the models in a video.</b> Where the decision model and the best trained model agree, and what the best model still gets wrong. Then a narrated video from a <a href="docs/examples/story.txt">seven-line script</a> the agent writes from these numbers.</td></tr>
<tr>
<td><pre>
predict runs/n0.mlp.model
join -w runs/n0.mlp.predictions.csv -c pred_label runs/jev.csv
rows -w "answer == pred_label" runs/jev.join.csv |
  evaluate -t category -n agree -o agree.metrics.json
# They agree on 76% of messages and are
# right on 97.7% of those.
chart runs/n0.mlp.metrics.json   # the most common mistakes
narrate story.txt                # 7 slides, 74 s, spoken
</pre></td>
<td><a href="docs/inbox.mp4"><img src="docs/inbox.gif" alt="The narrated video: title, triage chart, learning curves, agreement, mistakes"></a><br>Click for the video with sound.</td>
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
tables    profile      csv -> json/profile                rows      csv -> csv (filter, sort, columns)
          join         csv -> csv                         chart     csv|json/metrics -> image
models    train        dataset -> model    evaluate            model|csv -> json/metrics
          leaderboard  folder/metrics -> csv
          predict      model -> csv
order     shuffle      video|csv|file|folder/chunks -> same
          chunk        video|csv|file -> folder/chunks/same
judgment  decide       csv|file|folder -> csv/answers    a decision model: yes/no or a choice, with probabilities
          ask          csv|file|folder -> csv/answers    a fresh model: one line per piece
machine   activity ai-spend battery-log power-log left-running  text -> csv
video     narrate      file -> video (a script of "picture | words")
          render       folder/chunks/video -> same       reorder  folder/chunks/video -> video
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

Banking77 © PolyAI, CC BY 4.0 ([Casanueva et al., 2020](https://arxiv.org/abs/2003.04807)).
