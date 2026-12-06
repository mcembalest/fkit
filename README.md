# FKit

Agents increasingly work by writing code: bash in Claude Code and Codex, and
[Code Mode](https://blog.cloudflare.com/code-mode/) for tools
([Anthropic](https://www.anthropic.com/engineering/code-execution-with-mcp)). fkit is a set of
functions for them to call there. Each takes a file, writes its result beside it, and prints the
path, so the data stays out of the agent's context. Every call lands in a feed. macOS.

```
git clone https://github.com/mcembalest/fkit ~/fkit
~/fkit/fk env > /dev/null                                # link each function into ~/fkit/bin
echo 'export PATH="$HOME/fkit/bin:$PATH"' >> ~/.zshenv   # agents' shells read .zshenv
```

```
$ profile train.csv
10,003 rows, 2 columns
  text: text, 13–433 chars (median 47)
  category: 77 values, most common card_payment_fee_charged 2%, …
output: train.profile.json
```

## Triage an inbox

Banking77: 13,083 bank-customer messages, each labelled by a person with one of 77 intents.

```
u=https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data
curl -sLO "$u/{train,test}.csv"
profile train.csv
decide -s text -f triage.json -b 160 train.csv     # 10,003 messages, 4 questions each: 12 s, $0.20
chart -x topic -y urgent,fraud -a mean train.decide.csv
rows -w "fraud > 0.7" -s fraud train.decide.csv    # 534 messages; 96% fraud by the human labels
```

[triage.json](docs/examples/triage.json)

![Mean probability of urgent and fraud by topic](docs/triage.png)

## Train a suite of models

```
ds=$(csv-to-ds -t category -c text -T test.csv train.csv)
for n in 300 1000 3000 0; do
  s=$(ds-sample -n $n -t 0 -o runs/n$n.npz $ds)
  for a in linear knn forest mlp; do
    train -a $a -e 10 $s | evaluate
  done
done                                               # 16 models, 32 s
intents=$(jq -r '.columns.category.values|keys|join(",")' train.profile.json)
decide -s text -c "$intents" -o runs/jev.csv \
  -q "Which of these does the customer want help with?" test.csv
evaluate -t category -n jev runs/jev.csv          # no training: 84%
leaderboard runs
chart -x n_train -y accuracy -g algo runs/leaderboard.csv
```

![Accuracy by labelled examples for four models, against the decision model's line](docs/learning.png)

## Explain it in a video

```
predict runs/n0.mlp.model
join -w runs/n0.mlp.predictions.csv -c pred_label runs/jev.csv
rows -w "answer == pred_label" runs/jev.join.csv |
  evaluate -t category -n agree -o agree.metrics.json   # 76% of messages, 97.7% correct
chart runs/n0.mlp.metrics.json
narrate story.txt
```

[story.txt](docs/examples/story.txt), written by Claude from the numbers above.

[![The narrated video](docs/inbox.gif)](docs/inbox.mp4)

[Video with sound](docs/inbox.mp4)

## Run feed

```
fk log             # every call, newest first, with what it made
fk why model.npz   # the calls that made a file
```

<img src="docs/log.png" width="480">

## Write a function

```
fk new name        # functions/name.sh, from a template
```

```
#!/usr/bin/env bash
# desc: The first lines of a file.
# input: file
# returns: text
# opt:  -n | Lines | 10
```

## Functions

```
data      dataset-get  text -> dataset     ds-sample           dataset -> dataset
          csv-to-ds    csv -> dataset      ds-info             dataset -> text/json
tables    profile      csv -> json/profile                rows      csv -> csv (filter, sort, columns)
          join         csv -> csv                         chart     csv|json/metrics -> image
models    train        dataset -> model    evaluate            model|csv -> json/metrics
          leaderboard  folder/metrics -> csv
          predict      model -> csv
judgment  decide       csv|file|folder -> csv/answers    a decision model: yes/no or a choice, with probabilities
          ask          csv|file|folder -> csv/answers    a fresh model: one line per piece
machine   activity ai-spend battery-log power-log left-running  text -> csv   (this Mac: processes, Claude Code spend, battery)
video     narrate      file -> video (a script of "picture | words")
other     chunk shuffle render reorder score: cut a video, CSV or file into pieces, scramble and restore them
```

```
fk                 # list functions
fk sig             # every signature
fk verify          # test everything
```

Banking77 © PolyAI, CC BY 4.0 ([Casanueva et al., 2020](https://arxiv.org/abs/2003.04807)).
