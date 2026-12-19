# The log and blocks

## Calls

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

<img src="log.png" width="480">

## Blocks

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

