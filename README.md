# FKit

Agents increasingly work by writing code: bash in Claude Code and Codex, and
[Code Mode](https://blog.cloudflare.com/code-mode/) for tools
([Anthropic](https://www.anthropic.com/engineering/code-execution-with-mcp)). One machine may run
many of them at once.

fkit gives them typed functions to call from that code, and keeps a log of every function
application on the machine: what ran, on what, by which agent, what it made, what it cost. Any
agent can read the log in a few lines to answer:

- Is someone already doing this?
- Who made this file, and from what?
- What is running now, and whose is it?
- Has this exact call run before?

macOS.

```
git clone https://github.com/mcembalest/fkit ~/fkit
~/fkit/fk env > /dev/null    # link each function into ~/fkit/bin
# agents' shells read .zshenv
echo 'export PATH="$HOME/fkit/bin:$PATH"' >> ~/.zshenv
```

```
$ profile train.csv
10,003 rows, 2 columns
  text: text, 13–433 chars (median 47)
  category: 77 values, most common card_payment_fee_charged 2%, …
output: train.profile.json
```

## The log

```
$ fk log                                   # goal: the agents' view (not built yet)
last hour: 41 calls, 5 sessions
running  train -a mlp runs/n0.npz          3f2a inbox      2m   cpu 340%
done     decide -f triage.json train.csv   3f2a inbox      12s  $0.20  → train.decide.csv
done     chart runs/leaderboard.csv        9c1e report     1s          → leaderboard.png
reuse    evaluate runs/n0.mlp.model        9c1e report     40m ago     → n0.mlp.metrics.json

$ fk why train.decide.png                  # built
train.decide.png  ←  chart -x topic -y urgent,fraud -a mean
└─ train.decide.csv  ←  decide -s text -f triage.json -b 160
   └─ train.csv

$ fk log --json --since 1h --fn train      # goal
```

`fk log` today opens the same log as a feed for people, with each output in place:

<img src="docs/log.png" width="480">

## Triage an inbox

Banking77: 13,083 bank-customer messages, each labelled by a person with one of 77 intents.

```
gh=https://raw.githubusercontent.com/PolyAI-LDN
curl -sLO "$gh/task-specific-datasets/master/banking_data/{train,test}.csv"
profile train.csv
# 10,003 messages, 4 questions each: 12 s, $0.20
decide -s text -f triage.json -b 160 train.csv
chart -x topic -y urgent,fraud -a mean train.decide.csv
# 534 messages; 96% are fraud by the human labels
rows -w "fraud > 0.7" -s fraud train.decide.csv
```

[triage.json](docs/examples/triage.json)

![Mean probability of urgent and fraud by topic](docs/triage.png)

## Train a suite of models

```
ds=$(csv-to-ds -t category -c text -T test.csv train.csv)
# 16 models, 32 s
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
# no training: 84%
evaluate -t category -n jev runs/jev.csv
leaderboard runs
chart -x n_train -y accuracy -g algo runs/leaderboard.csv
```

![Accuracy by labelled examples for four models, against the decision model's line](docs/learning.png)

## Explain it in a video

```
predict runs/n0.mlp.model
join -w runs/n0.mlp.predictions.csv -c pred_label runs/jev.csv
# agree on 76% of messages, 97.7% correct
rows -w "answer == pred_label" runs/jev.join.csv |
  evaluate -t category -n agree -o agree.metrics.json
chart runs/n0.mlp.metrics.json
narrate story.txt
```

[story.txt](docs/examples/story.txt), written by Claude from the numbers above.

[![The narrated video](docs/inbox.gif)](docs/inbox.mp4)

[Video with sound](docs/inbox.mp4)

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
data       dataset-get   text -> dataset
           csv-to-ds     csv -> dataset
           ds-sample     dataset -> dataset
           ds-info       dataset -> text/json
tables     profile       csv -> json/profile
           rows          csv -> csv
           join          csv -> csv
           chart         csv|json/metrics -> image
models     train         dataset -> model
           evaluate      model|csv -> json/metrics
           predict       model -> csv
           leaderboard   folder/metrics -> csv
judgment   decide        csv|file|folder -> csv/answers
           ask           csv|file|folder -> csv/answers
video      narrate       file -> video
           chunk         video|csv|file -> folder/chunks/same
           shuffle       video|csv|file|folder/chunks -> same
           render        folder/chunks/video -> same
           reorder       folder/chunks/video -> video
           score         folder/chunks -> text/json
machine    activity      text -> csv
           ai-spend      text -> csv
           battery-log   text -> csv
           power-log     text -> csv
           left-running  text -> csv
```

```
fk                 # list functions
fk sig             # every signature
fk verify          # test everything
```

Banking77 © PolyAI, CC BY 4.0 ([Casanueva et al., 2020](https://arxiv.org/abs/2003.04807)).
