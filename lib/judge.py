#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""FKit's judgment functions: a model reads each piece so the caller doesn't. Standard library only.

decide: a decision ("System One") model answers one typed question about each piece, choosing from
        the options given. Backends, picked by -m (auto: the first with a key):
          jev     TypeSafe  POST https://api.typesafe.ai/v1/systemone   TYPESAFE_API_KEY
          luna    OpenAI    POST https://api.openai.com/v1/decisions    OPENAI_API_KEY
          claude  the claude CLI, many pieces per call (no probabilities, so no confidence)
ask:    a fresh language model reads each piece and answers a question in one line (claude CLI).

Pieces: a CSV's rows (id = an "id" column, else the row number), a file's lines, or a chunks
folder's text files. Both write a CSV (id, answer[, confidence]) and print a short view of it
to stderr: the counts for decide, the first answers for ask. Usage goes beside the CSV as JSON.
"""
import csv, io, json, os, subprocess, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cli
from cli import die, log, num, atomic, out_path

MAX_CHARS = 4000            # per piece, sent to a model
WORKERS = 8


# ---- pieces ------------------------------------------------------------------------------
def pieces(inp):
    p = Path(inp).expanduser()
    if p.is_dir():
        files = sorted(f for f in p.iterdir() if f.is_file() and not f.name.startswith("."))
        out = []
        for f in files:
            try:
                out.append((f.name, f.read_text()))
            except UnicodeDecodeError:
                die(f"{f.name} is not text: decide and ask read text pieces")
        return out
    if not p.is_file():
        die(f"no such file or folder: {p}")
    if p.suffix.lower() in (".csv", ".tsv"):
        rows = list(csv.DictReader(io.StringIO(p.read_text()), dialect=csv.excel_tab if p.suffix.lower() == ".tsv" else csv.excel))
        key = next((k for k in (rows[0].keys() if rows else []) if k.lower() == "id"), None)
        return [(r[key] if key else str(i), " | ".join(f"{k}: {v}" for k, v in r.items() if k != key)) for i, r in enumerate(rows)]
    return [(str(i), line) for i, line in enumerate(p.read_text().splitlines()) if line.strip()]


def write_csv(path: Path, header, rows):
    def w(t):
        with open(t, "w", newline="") as f:
            csv.writer(f).writerows([header, *rows])
    atomic(path, w)


# ---- backends ----------------------------------------------------------------------------
def post(url, key, body, extra=None):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Authorization": f"Bearer {key}",
                                 "Content-Type": "application/json", **(extra or {})})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt); continue
            die(f"{url} answered {e.code}: {e.read()[:300].decode(errors='replace')}")
        except urllib.error.URLError as e:
            if attempt < 3:
                time.sleep(2 ** attempt); continue
            die(f"{url}: {e.reason}")


def jev(items, q, options, usage):
    key = os.environ["TYPESAFE_API_KEY"]
    def one(item):
        r = post("https://api.typesafe.ai/v1/systemone", key, {"model": "jev-latest", "state": item[1][:MAX_CHARS],
                 "questions": {"q": {"type": "choice", "instructions": q, "criteria": {o: o for o in options}}}})
        a = r["answers"]["q"]
        usage["input_tokens"] += r.get("usage", {}).get("input_tokens", 0)
        return item[0], a.get("choice", ""), a.get("confidence", "")
    with ThreadPoolExecutor(WORKERS) as ex:
        return list(ex.map(one, items))


def luna(items, q, options, usage):
    key = os.environ["OPENAI_API_KEY"]
    def one(item):
        r = post("https://api.openai.com/v1/decisions", key, {"model": "gpt-6-luna", "input": item[1][:MAX_CHARS],
                 "questions": [{"type": "choice", "name": "q", "instructions": q,
                                "choices": [{"value": o, "description": o} for o in options]}]})
        a = next((a for a in r.get("answers", []) if a.get("name") == "q"), {})
        usage["input_tokens"] += r.get("usage", {}).get("input_tokens", 0)
        return item[0], a.get("choice", ""), a.get("confidence", "")
    with ThreadPoolExecutor(WORKERS) as ex:
        return list(ex.map(one, items))


def claude(prompt, system, usage):
    """One headless call to the claude CLI; returns its text."""
    cmd = ["claude", "-p", "--model", os.environ.get("FK_CLAUDE_MODEL", "haiku"), "--output-format", "json",
           "--system-prompt", system, "--no-session-persistence", "--strict-mcp-config"]
    for attempt in range(3):
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=300)
        try:
            d = json.loads(r.stdout)
        except json.JSONDecodeError:
            if attempt < 2:
                continue
            die(f"claude CLI failed: {(r.stderr or r.stdout)[:300]}")
        u = d.get("usage", {})
        usage["input_tokens"] += sum(u.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        usage["output_tokens"] += u.get("output_tokens", 0)
        usage["cost_usd"] += d.get("total_cost_usd", 0) or 0
        usage["calls"] += 1
        return d.get("result", "")


def numbered(batch):
    return "\n".join(f"{n}\t{' '.join(text.split())[:MAX_CHARS]}" for n, (_, text) in enumerate(batch, 1))


def by_number(text, size):
    got = {}
    for line in text.splitlines():
        n, _, a = line.strip().partition("\t")
        if n.isdigit() and 1 <= int(n) <= size:
            got[int(n)] = a.strip()
    return got


def claude_decide(items, q, options, usage, size, retry=True):
    system = ("You label items. For each numbered item, answer the question with exactly one of the options. "
              "Reply with one line per item: the item number, a tab, the option. Nothing else.")
    def run(batch):
        got = by_number(claude(f"Question: {q}\nOptions: {', '.join(options)}\n\nItems:\n{numbered(batch)}", system, usage), len(batch))
        return [(i, got.get(n, "") if got.get(n, "") in options else "", "") for n, (i, _) in enumerate(batch, 1)]
    batches = [items[k:k + size] for k in range(0, len(items), size)]
    with ThreadPoolExecutor(WORKERS) as ex:
        rows = [r for b in ex.map(run, batches) for r in b]
    missed = [it for it, r in zip(items, rows) if not r[1]]
    if missed and retry:                                  # one more try for answers that were missing or off-list
        fixed = {r[0]: r for r in claude_decide(missed, q, options, usage, size, retry=False)}
        rows = [fixed.get(r[0], r) for r in rows]
    return rows


# ---- decide ------------------------------------------------------------------------------
def decide(inp, opts):
    q, options = opts["-q"], [o.strip() for o in opts["-c"].split(",") if o.strip()]
    if not q or len(options) < 2:
        die('needs a question and at least two choices: decide -q "Is this spam?" -c spam,ham input')
    items = pieces(inp)
    if not items:
        die(f"no pieces in {inp}")
    backend = opts["-m"]
    if backend == "auto":
        backend = "jev" if os.environ.get("TYPESAFE_API_KEY") else "luna" if os.environ.get("OPENAI_API_KEY") else "claude"
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "calls": 0}
    log(f"deciding {len(items)} pieces with {backend}…")
    t = time.time()
    if backend == "jev":
        rows = jev(items, q, options, usage)
    elif backend == "luna":
        rows = luna(items, q, options, usage)
    else:
        rows = claude_decide(items, q, options, usage, int(num(opts, "-b") or 40))
    out = out_path(inp, opts, ".decide.csv")
    write_csv(out, ["id", "answer", "confidence"], rows)
    counts = {o: sum(r[1] == o for r in rows) for o in options}
    blank = sum(not r[1] for r in rows)
    log("  ".join(f"{o} {n}" for o, n in counts.items()) + (f"  unanswered {blank}" if blank else ""))
    atomic(out.with_suffix(".json"), lambda p: p.write_text(json.dumps(
        {"question": q, "options": options, "backend": backend, "pieces": len(items), "seconds": round(time.time() - t, 1),
         "usage": usage, "counts": counts, "unanswered": blank}, indent=2) + "\n"))
    return out


# ---- ask ---------------------------------------------------------------------------------
def ask(inp, opts):
    q = opts["-q"]
    if not q:
        die('needs a question: ask -q "What does the customer want?" input')
    items = pieces(inp)
    if not items:
        die(f"no pieces in {inp}")
    size = int(num(opts, "-b") or 20)
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "calls": 0}
    system = ("Answer the question about each numbered item in one short line of plain text. "
              "Reply with one line per item: the item number, a tab, the answer. Nothing else.")
    def run(batch):
        got = by_number(claude(f"Question: {q}\n\nItems:\n{numbered(batch)}", system, usage), len(batch))
        return [(i, got.get(n, "")) for n, (i, _) in enumerate(batch, 1)]
    log(f"asking about {len(items)} pieces…")
    t = time.time()
    with ThreadPoolExecutor(WORKERS) as ex:
        rows = [r for b in ex.map(run, [items[k:k + size] for k in range(0, len(items), size)]) for r in b]
    out = out_path(inp, opts, ".ask.csv")
    write_csv(out, ["id", "answer"], rows)
    for i, a in rows[:3]:
        log(f"  {i}: {a[:100]}")
    atomic(out.with_suffix(".json"), lambda p: p.write_text(json.dumps(
        {"question": q, "backend": "claude", "pieces": len(items), "seconds": round(time.time() - t, 1), "usage": usage}, indent=2) + "\n"))
    return out


if __name__ == "__main__":
    cli.main(globals())
