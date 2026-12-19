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

## What an agent sees

```
$ fk
data      csv-to-ds     csv -> dataset
          dataset-get   text -> dataset
          ds-info       dataset -> text/json
          ds-sample     dataset -> dataset
tables    chart         csv|json/metrics -> image
          group         csv|parquet -> csv
          join          csv|parquet -> csv
          map           folder -> csv
          profile       csv|parquet -> json/profile
          rows          csv|parquet -> csv
models    evaluate      model|csv -> json/metrics
          leaderboard   folder/metrics -> csv
          predict       model -> csv
          train         dataset -> model
judgment  ask           csv|folder/chunks|file -> csv/answers
          decide        csv|folder/chunks|file -> csv/answers
video     chunk         video|csv|file -> folder/chunks/same
          narrate       file -> video
          render        folder/chunks/video|json/shuffle-run -> same
          reorder       folder/chunks/video|json/shuffle-run -> video
          score         folder/chunks|json/shuffle-run -> text/json
          shuffle       folder/chunks|video|csv|file -> same
machine   activity      text -> csv
          ai-spend      text -> csv
          battery-log   text -> csv
          left-running  text -> csv
          power-log     text -> csv

NAME -h          what it does, its options
fk log           what ran on this machine: by whom, on what, what it made, what it cost
                 (--running, --since 1h, --fn NAME, --session ID, --json)
fk feed          the same log as a page, with each output in place
fk why PATH      the calls that made a file
fk new NAME      write a function (fk sig, fk check, fk verify, fk env)
```

```
$ decide -h
decide: csv|folder/chunks|file -> csv/answers
A decision model answers typed questions about each piece (yes/no probabilities, or
choices); a CSV, one column per question.
  -f file    Questions (JSON, TypeSafe format)
  -q         Question
  -y         Yes means
  -n         No means
  -c         Choices, comma-separated (none: yes/no)
  -s         Columns to read (CSV; default all but id)
  -m         Model (auto|jev|luna|claude)   default auto
  -b         Pieces per call (jev, claude; jev 1 = a call per piece)   default 40
  -o file    Save to
```

```
$ profile train.csv
10,003 rows, 2 columns
  text: text, 13–433 chars (median 47)
  category: 77 values: card_payment_fee_charged 2%, …
train.profile.json

$ chart story.mp4
fk: contract broken: input story.mp4 is not a csv|json/metrics

$ csv-to-ds -o full.ds train.csv
error: -o full.ds: a dataset is saved as .npz (fk csv-to-ds -h for usage)
```

## The log

```
$ fk log --running
running now: 1 call, 1 session
running  train runs/n0.npz -a mlp -e 300    afe9 inbox      4s  cpu 47%

# a second agent, same call
$ train -a mlp -e 300 runs/n0.npz
waiting: the same call is running (afe9 inbox, started 4s ago)
reused: the same call ran 1s ago, afe9 inbox (--fresh runs it again)
runs/n0.mlp.model

$ fk log --since 1h --fn train -n 3
last 1h: 131 calls, 2 sessions (latest 3; -n for more)
done     train runs/n0.npz -a mlp -e 200    afe9 inbox        48s  → runs/n0.mlp.model
done     train runs/n0.npz -a mlp -e 300    afe9 inbox        70s  → runs/n0.mlp.model
reuse    train runs/n0.npz -a mlp -e 300    ba4e inbox     2m ago  → runs/n0.mlp.model

$ fk why train.decide.png
train.decide.png  ←  chart -x topic -y urgent,fraud -a mean
└─ train.decide.csv  ←  decide -s text -f triage.json -b 160
   └─ train.csv
```

```
$ fk feed
```

<img src="docs/log.png" width="480">

## Every block

Every Bash block an agent ran, read from its session transcripts: no setup, and it covers what ran before fkit.
A block is typed by the files it read and made. Programs it ran (python3.11, bash) and folders it only `cd`'d into
are not inputs.

```
$ fk block vBLjzGEt
block vBLjzGEt  code/py|csv -> csv  session 1ee44242   ~
2026-12-19 05:36:50 0s exit 0 Run the script again on its output
cd /tmp/fkdemo && uv run --no-project python top.py top.csv sales > top1.csv
  input  code/py    /private/tmp/fkdemo/top.py
  input  csv        /private/tmp/fkdemo/top.csv
  output csv        /private/tmp/fkdemo/top1.csv

$ fk why /tmp/fkdemo/top1.csv
top1.csv  ←  block vBLjzGEt (1ee4 ~): cd /tmp/fkdemo && uv run --no-project python top.py top.csv sales > t…
   top.py  ←  block cLaxid2u (1ee4 ~): mkdir -p /tmp/fkdemo && cd /tmp/fkdemo && printf 'region,month,sales\…
   top.csv  ←  block Hn6SPFiH (1ee4 ~): cd /tmp/fkdemo && uv run --no-project python top.py sales.csv sales >…
      sales.csv  ←  block cLaxid2u (1ee4 ~): mkdir -p /tmp/fkdemo && cd /tmp/fkdemo && printf 'region,month,sales\…
      top.py  ←  block cLaxid2u (1ee4 ~): mkdir -p /tmp/fkdemo && cd /tmp/fkdemo && printf 'region,month,sales\…

# scripts a block wrote and later blocks ran, in no repository; fk keep SCRIPT NAME makes one a function
$ fk scripts | grep fkdemo
   2 runs   2 different  csv -> csv              37s ago  /private/tmp/fkdemo/top.py
```

## Triage an inbox

Banking77: 13,083 bank-customer messages, each labelled by a person with one of 77 intents.

```
$ gh=https://raw.githubusercontent.com/PolyAI-LDN
$ curl -sLO "$gh/task-specific-datasets/master/banking_data/{train,test}.csv"

$ decide -s text -f triage.json -b 160 train.csv
10,003 pieces × 4 questions, jev: 251 calls, 8 s, $0.20
  topic: cards 2,089  transfers 1,682  top-ups 1,620  cash and ATMs 1,013  … 4 more
  urgent: yes 992  no 7,578  unsettled 1,433
  fraud: yes 536  no 9,327  unsettled 140
  frustrated: yes 882  no 6,378  unsettled 2,743
train.decide.csv

$ chart -x topic -y urgent,fraud -a mean train.decide.csv
bar: mean of urgent, fraud by topic
                           urgent  fraud
  refunds and disputes       0.44   0.37
  cash and ATMs              0.44   0.17
  transfers                  0.21   0.07
  account and identity       0.21   0.04
  cards                      0.19   0.04
  top-ups                    0.20   0.03
  card payments              0.17   0.04
  exchange and currencies    0.08   0.03
train.decide.png

$ rows -w "fraud > 0.7" -s fraud -c text,category,fraud -n 3 train.decide.csv
536 of 10,003 rows, kept the first 3
                                              text                       category  fraud
Someone else used my card to withdraw cash from... cash_withdrawal_not_recognised   0.99
There are fraudulent charges that I didn't make...               compromised_card   0.99
I need your help immediately.  There is a 500£ ... cash_withdrawal_not_recognised   0.99
train.decide.rows.csv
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
done
# 16 models: 56 s. The same block again: 5 s, every call reused.
```

```
$ intents=$(jq -r '.columns.category.values|keys|join(",")' train.profile.json)
$ decide -s text -c "$intents" -o runs/jev.csv \
    -q "Which of these does the customer want help with?" test.csv
3,080 pieces × 1 question, jev: 77 calls, 5 s, $0.20
  change_pin 75  card_acceptance 71  exchange_rate 66  declined_card_payment 64  … 73 more
runs/jev.csv

$ evaluate -t category -n jev runs/jev.csv
jev: accuracy 0.8409, macro-F1 0.8318 on 3,080 answers
runs/jev.metrics.json

$ leaderboard runs
17 models, best 8
  algo n_train  accuracy  macro_f1  train_s
   mlp  10,003    0.8536    0.8544     3.55
forest  10,003    0.8455    0.8458     2.32
linear  10,003    0.8425    0.8430     2.65
   jev       -    0.8409    0.8318        -
forest   3,000    0.7614    0.7592     1.10
linear   3,000    0.7494    0.7495     1.34
   mlp   3,000    0.7425    0.7440     1.68
forest   1,000    0.6117    0.6005     1.15
runs/leaderboard.csv

$ chart -x n_train -y accuracy -g algo runs/leaderboard.csv
line: accuracy by n_train and algo
           300  1,000  3,000  10,003  none
  forest  0.39   0.61   0.76    0.85
  jev                                 0.84
  knn     0.17   0.29   0.50    0.59
  linear  0.38   0.58   0.75    0.84
  mlp     0.27   0.54   0.74    0.85
runs/leaderboard.png
```

![Accuracy by labelled examples for four models, against the decision model's line](docs/learning.png)

## Explain it in a video

```
$ predict runs/n0.mlp.model
runs/n0.mlp.predictions.csv

$ join -w runs/n0.mlp.predictions.csv -c pred_label runs/jev.csv
3,080 rows, 6 columns: id, text, category, answer, probability, pred_label
runs/jev.join.csv

$ rows -w "answer == pred_label" -c category,answer runs/jev.join.csv |
    evaluate -t category -n agree
2,334 of 3,080 rows
    category                 answer
card_arrival           card_arrival
card_arrival           card_arrival
card_arrival           card_arrival
card_arrival card_delivery_estimate
card_arrival           card_arrival
agree: accuracy 0.9777, macro-F1 0.9602 on 2,334 answers
runs/jev.join.rows.metrics.json

$ chart runs/n0.mlp.metrics.json
most common mistakes, true → predicted:
     7  why_verify_identity  →  verify_my_identity
     6  getting_virtual_card  →  get_disposable_virtual_card
     6  balance_not_updated_after_bank_transfer  →  transfer_not_received_by_recipient
     5  fiat_currency_support  →  exchange_via_app
     5  pin_blocked  →  change_pin
runs/n0.mlp.metrics.png

$ narrate story.txt
7 slides, 73 s
story.mp4
```

[story.txt](docs/examples/story.txt), written by Claude from the numbers above.

[![The narrated video](docs/inbox.gif)](docs/inbox.mp4)

[Video with sound](docs/inbox.mp4)

## One block or many

```
# the suite above, four agents, one style each
style                turns   bash calls   input tokens read   wall
one function a call     46           46           1,941,177   198 s
one block               10            9             402,361   106 s
parallel calls           9           17             344,595    88 s
no instruction           9            8             358,234   127 s
```

## Write a function

```
fk new name        # functions/name.sh, from a template
```

```
#!/usr/bin/env bash
# desc: The first lines of a file.
# input: file
# returns: text
# group: tables
# opt:  -n | Lines | 10
```

Banking77 © PolyAI, CC BY 4.0 ([Casanueva et al., 2020](https://arxiv.org/abs/2003.04807)).
