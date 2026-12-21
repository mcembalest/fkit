#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""FKit's judgment functions: a model reads each piece so the caller doesn't. Standard library only.

decide: a decision ("System One") model answers typed questions about each piece. -f names a JSON
        file of questions in TypeSafe's format ({"name": {"type": "noul", "instructions": ...}}), all
        asked together, one column each (a noul's probability; a choice and its probability). Or one
        question with -q. With no -c
        it is a yes/no question and the answer is a probability (yes above 0.7, no below 0.3,
        unsettled between); with -c it picks one of the choices. Backends, picked by -m (auto: the
        first with a key):
          jev     TypeSafe  POST https://api.typesafe.ai/v1/systemone
                  key: TYPESAFE_API_KEY, or a login-Keychain item of that name
          gemini  Google    POST https://generativelanguage.googleapis.com/v1beta/decisions (gemini-decision-2)
                  key: GEMINI_API_KEY, or a login-Keychain item (FK_GEMINI_KEYCHAIN / GEMINI_API_KEY / gemini-api)
                  supports text, CSV, and multimodal image/PDF files ($0.10/1M input, $0 output)
          luna    OpenAI    POST https://api.openai.com/v1/decisions    OPENAI_API_KEY
          claude  the claude CLI, many pieces per call (no probabilities)
ask:    a fresh language model reads each piece and answers a question in one line (claude CLI).

Pieces: a CSV's rows (id = an "id" column, else the row number), a file's lines, or a chunks
folder's text files (or image/PDF files for gemini). Both write a CSV (id, answer[, confidence]) and print a short view of it
to stderr: the counts for decide, the first answers for ask. Usage goes beside the CSV as JSON.
"""
import base64, csv, io, json, os, subprocess, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cli
from cli import die, log, num, atomic, out_path

MAX_CHARS = 4000            # per piece, sent to a model
WORKERS = 8
YES, NO = 0.7, 0.3          # a yes/no probability above YES reads as yes, below NO as no
GEMINI_DECISION_USD_PER_TOKEN = 0.10e-6
MEDIA_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".pdf": "application/pdf"}


def typesafe_key():
    k = os.environ.get("TYPESAFE_API_KEY")
    if not k and sys.platform == "darwin":
        for name in ("TYPESAFE_API_KEY", "typesafe-api-key"):
            r = subprocess.run(["security", "find-generic-password", "-s", name, "-w"], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
    return k


def gemini_key():
    k = os.environ.get("GEMINI_API_KEY")
    if not k and sys.platform == "darwin":
        names = [n for n in (os.environ.get("FK_GEMINI_KEYCHAIN"), "GEMINI_API_KEY", "gemini-api") if n]
        for name in names:
            r = subprocess.run(["security", "find-generic-password", "-s", name, "-w"], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
    return k


def media_part(p: Path):
    mime = MEDIA_MIME.get(p.suffix.lower())
    if not mime:
        return None
    kind = "document" if mime == "application/pdf" else "image"
    return {"type": kind, "data": base64.b64encode(p.read_bytes()).decode("ascii"), "mime_type": mime}


# ---- pieces ------------------------------------------------------------------------------
def pieces(inp, cols="", allow_media=False):
    """(id, text, state) per piece. cols: for a CSV, the columns the model reads (default: all but id)."""
    p = Path(inp).expanduser()
    if p.is_dir():
        files = sorted(f for f in p.iterdir() if f.is_file() and not f.name.startswith("."))
        out = []
        for f in files:
            if allow_media and (part := media_part(f)):
                out.append((f.name, f.name, {"_media": part, "file": f.name}))
                continue
            try:
                t = f.read_text(); out.append((f.name, t, {"text": t}))
            except UnicodeDecodeError:
                die(f"{f.name} is not text: decide and ask read text pieces (use -m gemini for images/PDFs)")
        return out
    if not p.is_file():
        die(f"no such file or folder: {p}")
    if allow_media and (part := media_part(p)):
        return [(p.name, p.name, {"_media": part, "file": p.name})]
    if p.suffix.lower() in (".csv", ".tsv"):
        rows = list(csv.DictReader(io.StringIO(p.read_text()), dialect=csv.excel_tab if p.suffix.lower() == ".tsv" else csv.excel))
        key = next((k for k in (rows[0].keys() if rows else []) if k.lower() == "id"), None)
        read = [c.strip() for c in cols.split(",") if c.strip()]
        if rows and (bad := [c for c in read if c not in rows[0]]):
            die(f"no column {', '.join(bad)}; columns: {', '.join(rows[0])}")
        out = []
        for i, r in enumerate(rows):
            st = {k: v for k, v in r.items() if k != key and (not read or k in read)}
            out.append((r[key] if key else str(i), " | ".join(f"{k}: {v}" for k, v in st.items()), st))
        return out
    return [(str(i), line, {"text": line}) for i, line in enumerate(p.read_text().splitlines()) if line.strip()]


def with_input(inp, header, rows):
    """A CSV input's columns carried beside the answers, so one file holds both."""
    p = Path(inp).expanduser()
    if p.suffix.lower() not in (".csv", ".tsv") or not p.is_file():
        return header, rows
    src = list(csv.DictReader(io.StringIO(p.read_text()), dialect=csv.excel_tab if p.suffix.lower() == ".tsv" else csv.excel))
    if not src:
        return header, rows
    key = next((k for k in src[0] if k.lower() == "id"), None)
    keep = [k for k in src[0] if k != key and k not in header]
    by = {(r[key] if key else str(i)): r for i, r in enumerate(src)}
    return [header[0], *keep, *header[1:]], [[r[0], *(by.get(str(r[0]), {}).get(k, "") for k in keep), *r[1:]] for r in rows]


def write_csv(path: Path, header, rows):
    def w(t):
        with open(t, "w", newline="") as f:
            csv.writer(f).writerows([header, *rows])
    atomic(path, w)


# ---- backends ----------------------------------------------------------------------------
def post(url, key, body, extra=None, auth_header="Authorization"):
    headers = {"Content-Type": "application/json", **(extra or {})}
    if auth_header == "Authorization":
        headers["Authorization"] = f"Bearer {key}"
    elif auth_header:
        headers[auth_header] = key
    req = urllib.request.Request(url, json.dumps(body).encode(), headers)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < 5:
                time.sleep(float(e.headers.get("retry-after") or 2 ** attempt)); continue
            die(f"{url} answered {e.code}: {e.read()[:300].decode(errors='replace')}")
        except urllib.error.URLError as e:
            if attempt < 3:
                time.sleep(2 ** attempt); continue
            die(f"{url}: {e.reason}")


def question(q, options, yes_means, no_means):
    if options:
        return {"type": "choice", "instructions": q, "criteria": {o: o for o in options}}
    crit = {k: v for k, v in (("true", yes_means), ("false", no_means)) if v}
    return {"type": "noul", "instructions": q, **({"criteria": crit} if crit else {})}


def jev_all(items, questions, usage, per=1):
    """Every question about every piece, as {name: answer} per piece.

    per=1: one request per piece, its state in named fields, every question asked together.
    per>1: one request per `per` pieces, each a named field of the state (piece_0, piece_1, …),
    and each question asked once per piece ("About piece_3: …", key "<name>__3"). Putting the
    piece in the question instead cost about 0.1 F1 on Banking77; this layout kept F1 within 0.03."""
    key = typesafe_key()
    def send(state, qs):
        r = post("https://api.typesafe.ai/v1/systemone", key, {"model": "jev-latest", "state": state, "questions": qs})
        usage["input_tokens"] += r.get("usage", {}).get("input_tokens", 0); usage["calls"] += 1
        usage["model"] = r.get("model", usage.get("model"))
        return r["answers"]                                # a failed call has already stopped the run: never read as "no"
    if per <= 1:
        with ThreadPoolExecutor(WORKERS) as ex:
            return list(ex.map(lambda item: send(item[2], questions), items))
    groups = [items[i:i + per] for i in range(0, len(items), per)]
    def one(group):
        state = {f"piece_{n}": it[2]["text"] if list(it[2]) == ["text"] else it[2] for n, it in enumerate(group)}
        qs = {f"{name}__{n}": {**q, "instructions": f"About piece_{n}: {q['instructions']}"}
              for n in range(len(group)) for name, q in questions.items()}
        a = send(state, qs)
        return [{name: a[f"{name}__{n}"] for name in questions} for n in range(len(group))]
    with ThreadPoolExecutor(WORKERS) as ex:
        return [x for part in ex.map(one, groups) for x in part]


def jev(items, ask_, usage, per=1):
    # a Choice is gated on its chosen option's probability (TypeSafe: confidence adds nothing for a fixed set)
    pick = lambda a: a["noul"] if a["type"] == "noul" else (a["choice"], a.get("probabilities", {}).get(a["choice"]))
    return [pick(a["q"]) for a in jev_all(items, {"q": ask_}, usage, per)]


def _gemini_q(q):
    """Adapt TypeSafe-format question dict to Google Decisions API (`noul` carries criteria in instructions)."""
    if q.get("type") == "noul":
        crit = q.get("criteria") or {}
        extra = [f"True means: {crit['true']}" for _ in (1,) if crit.get("true")] + [f"False means: {crit['false']}" for _ in (1,) if crit.get("false")]
        inst = q["instructions"] + ("\n\n" + "\n".join(extra) if extra else "")
        return {"type": "noul", "instructions": inst}
    return {k: v for k, v in q.items() if k in ("type", "instructions", "criteria")}


def gemini_all(items, questions, usage, per=1):
    """Google Decisions API (`gemini-decision-2`, $0.10/1M input, $0 output, text or multimodal)."""
    key = gemini_key()
    model = os.environ.get("FK_GEMINI_DECISION_MODEL", "gemini-decision-2")
    url = "https://generativelanguage.googleapis.com/v1beta/decisions"
    gqs = {name: _gemini_q(q) for name, q in questions.items()}
    has_media = any("_media" in it[2] for it in items)

    def send(inp_payload, qs):
        r = post(url, key, {"model": model, "input": inp_payload, "questions": qs}, auth_header="x-goog-api-key")
        tok = r.get("usage", {}).get("total_input_tokens", 0)
        usage["input_tokens"] += tok
        usage["cost_usd"] = usage.get("cost_usd", 0.0) + tok * GEMINI_DECISION_USD_PER_TOKEN
        usage["calls"] += 1
        usage["model"] = model
        return r["answers"]

    if per <= 1 or has_media:
        def one_item(it):
            st = it[2]
            if "_media" in st:
                payload = [{"type": "text", "text": json.dumps({"file": st.get("file", it[0])})}, st["_media"]]
            else:
                payload = json.dumps(st)
            return send(payload, gqs)
        with ThreadPoolExecutor(WORKERS) as ex:
            return list(ex.map(one_item, items))

    groups = [items[i:i + per] for i in range(0, len(items), per)]
    def one_group(group):
        state = {f"piece_{n}": it[2]["text"] if list(it[2]) == ["text"] else it[2] for n, it in enumerate(group)}
        qs = {f"{name}__{n}": {**q, "instructions": f"About piece_{n}: {q['instructions']}"}
              for n in range(len(group)) for name, q in gqs.items()}
        a = send(json.dumps(state), qs)
        return [{name: a[f"{name}__{n}"] for name in questions} for n in range(len(group))]
    with ThreadPoolExecutor(WORKERS) as ex:
        return [x for part in ex.map(one_group, groups) for x in part]


def gemini(items, ask_, usage, per=1):
    pick = lambda a: a["noul"] if a["type"] == "noul" else (a["choice"], a.get("probabilities", {}).get(a["choice"]))
    return [pick(a["q"]) for a in gemini_all(items, {"q": ask_}, usage, per)]


def luna(items, ask_, usage):
    key = os.environ["OPENAI_API_KEY"]
    noul = ask_["type"] == "noul"
    qq = {"type": "predicate" if noul else "choice", "name": "q", "instructions": ask_["instructions"]}
    if not noul:
        qq["choices"] = [{"value": o, "description": o} for o in ask_["criteria"]]
    def one(item):
        r = post("https://api.openai.com/v1/decisions", key, {"model": "gpt-6-luna", "input": json.dumps(item[2]), "questions": [qq]})
        usage["input_tokens"] += r.get("usage", {}).get("input_tokens", 0); usage["calls"] += 1
        a = next(a for a in r["answers"] if a.get("name") == "q")
        return a["probability"] if noul else (a["choice"], next((x["probability"] for x in a.get("probabilities", []) if x.get("value") == a["choice"]), None))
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
    return "\n".join(f"{n}\t{' '.join(it[1].split())[:MAX_CHARS]}" for n, it in enumerate(batch, 1))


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
        return [(it[0], got.get(n, "") if got.get(n, "") in options else "", "") for n, it in enumerate(batch, 1)]
    batches = [items[k:k + size] for k in range(0, len(items), size)]
    with ThreadPoolExecutor(WORKERS) as ex:
        rows = [r for b in ex.map(run, batches) for r in b]
    missed = [it for it, r in zip(items, rows) if not r[1]]
    if missed and retry:                                  # one more try for answers that were missing or off-list
        fixed = {r[0]: r for r in claude_decide(missed, q, options, usage, size, retry=False)}
        rows = [fixed.get(r[0], r) for r in rows]
    return rows


# ---- decide ------------------------------------------------------------------------------
def decide_many(inp, opts):
    try:
        questions = json.loads(Path(opts["-f"]).expanduser().read_text())
    except (OSError, ValueError) as e:
        die(f"-f needs a JSON file of questions: {e}")
    if not isinstance(questions, dict) or not questions:
        die('-f: expected {"name": {"type": "noul", "instructions": "..."}, ...}')
    backend = opts.get("-m", "auto")
    if backend == "auto":
        backend = "jev" if typesafe_key() else "gemini" if gemini_key() else "jev"
    if backend == "jev" and not typesafe_key():
        die("-f asks Jev, and there is no TypeSafe key: set TYPESAFE_API_KEY (or pass -m gemini with GEMINI_API_KEY)")
    if backend == "gemini" and not gemini_key():
        die("-f asks Gemini, and there is no Gemini key: set GEMINI_API_KEY or add it to the login Keychain")
    if backend not in ("jev", "gemini"):
        die(f"-f supports jev or gemini (got {backend})")
    items = pieces(inp, opts.get("-s", ""), allow_media=(backend == "gemini"))
    if not items:
        die(f"no pieces in {inp}")
    usage = {"input_tokens": 0, "cost_usd": 0.0, "calls": 0}
    if sys.stderr.isatty():
        log(f"asking {len(questions)} questions about each of {len(items)} pieces with {backend}…")
    t = time.time()
    per = max(1, int(num(opts, "-b") or 40) // len(questions))
    got = gemini_all(items, questions, usage, per) if backend == "gemini" else jev_all(items, questions, usage, per)
    header, rows = ["id"], []
    for name, q in questions.items():
        header += [name] if q.get("type") in ("noul", "score") else [name, f"{name}_p"]
    for it, ans in zip(items, got):
        row = [it[0]]
        for name, q in questions.items():
            a = ans[name]
            if a["type"] == "noul":
                row += [round(a["noul"], 4)]
            elif a["type"] == "score":
                row += [round(a["score"], 4)]
            else:
                row += [a.get("choice"), round(a.get("probabilities", {}).get(a.get("choice"), 0), 4)]
        rows.append(row)
    out = out_path(inp, opts, ".decide.csv")
    write_csv(out, *with_input(inp, header, rows))
    log(spent(len(items), f"{len(questions)} questions", backend, usage, time.time() - t))
    for name, q in questions.items():                       # the view: clear yeses per yes/no question, top choices otherwise
        if q.get("type") == "noul":
            vals = [a[name]["noul"] for a in got]
            log(f"  {name}: yes {sum(v > YES for v in vals):,}  no {sum(v < NO for v in vals):,}  unsettled {sum(NO <= v <= YES for v in vals):,}")
        elif q.get("type") == "score":
            vals = [a[name]["score"] for a in got]
            log(f"  {name}: mean {sum(vals) / len(vals):.2f}  min {min(vals):.2f}  max {max(vals):.2f}")
        else:
            log(f"  {name}: " + tally([a[name].get("choice") for a in got]))
    atomic(out.with_suffix(".json"), lambda p: p.write_text(json.dumps(
        {"questions": questions, "backend": backend, "pieces": len(items), "seconds": round(time.time() - t, 1), "usage": usage}, indent=2) + "\n"))
    return out


def spent(n, what, backend, usage, secs):
    usd = usage.get("cost_usd") or (usage.get("input_tokens", 0) * 0.042e-6 if backend == "jev" else 0)
    return f"{n:,} pieces × {what}, {backend}: {usage.get('calls', 0):,} calls, {secs:.0f} s" + (f", ${usd:.2f}" if usd >= 0.005 else f", ${usd:.4f}" if usd > 0 else "")


def tally(answers, top=4):
    """The most common answers with counts; the rest folded into one count."""
    from collections import Counter
    c = Counter(answers).most_common()
    s = "  ".join(f"{a} {n:,}" for a, n in c[:top])
    return s + (f"  … {len(c) - top} more" if len(c) > top else "")


def decide(inp, opts):
    if opts.get("-f"):
        return decide_many(inp, opts)
    q = opts["-q"]
    options = [o.strip() for o in opts["-c"].split(",") if o.strip()]
    if not q or len(options) == 1:
        die('needs a question, and either no choices (yes/no) or two or more: decide -q "Is this spam?" input')
    backend = opts["-m"]
    if backend == "auto":
        backend = "jev" if typesafe_key() else "gemini" if gemini_key() else "luna" if os.environ.get("OPENAI_API_KEY") else "claude"
    if backend == "jev" and not typesafe_key():
        die("no TypeSafe key: set TYPESAFE_API_KEY, or add it to the login Keychain: security add-generic-password -s TYPESAFE_API_KEY -a \"$USER\" -w")
    if backend == "gemini" and not gemini_key():
        die("no Gemini key: set GEMINI_API_KEY, or add it to the login Keychain: security add-generic-password -s GEMINI_API_KEY -a \"$USER\" -w")
    items = pieces(inp, opts.get("-s", ""), allow_media=(backend == "gemini"))
    if not items:
        die(f"no pieces in {inp}")
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "calls": 0}
    if sys.stderr.isatty():
        log(f"deciding {len(items)} pieces with {backend}…")
    t = time.time()
    ask_ = question(q, options, opts["-y"], opts["-n"])
    if backend in ("jev", "gemini", "luna"):
        per = int(num(opts, "-b") or 40)
        got = jev(items, ask_, usage, per) if backend == "jev" else gemini(items, ask_, usage, per) if backend == "gemini" else luna(items, ask_, usage)
        if options:
            header, rows = ["id", "answer", "probability"], [(it[0], a, None if c is None else round(c, 4)) for it, (a, c) in zip(items, got)]
        else:
            read = lambda p: "yes" if p > YES else "no" if p < NO else "unsettled"
            header, rows = ["id", "answer", "probability"], [(it[0], read(p), round(p, 4)) for it, p in zip(items, got)]
    else:
        rows = claude_decide(items, q, options or ["yes", "no"], usage, int(num(opts, "-b") or 40))
        header = ["id", "answer", "probability"]
    out = out_path(inp, opts, ".decide.csv")
    write_csv(out, *with_input(inp, header, rows))
    kinds = options or ["yes", "no", "unsettled"]
    counts = {o: sum(r[1] == o for r in rows) for o in kinds}
    blank = sum(not r[1] for r in rows)
    log(spent(len(items), "1 question", backend, usage, time.time() - t))
    log("  " + tally([r[1] for r in rows if r[1]]) + (f"  unanswered {blank:,}" if blank else ""))
    atomic(out.with_suffix(".json"), lambda p: p.write_text(json.dumps(
        {"request_question": ask_, "backend": backend, "pieces": len(items), "seconds": round(time.time() - t, 1),
         "usage": usage, "counts": counts, "unanswered": blank}, indent=2) + "\n"))
    return out


# ---- ask ---------------------------------------------------------------------------------
def ask(inp, opts):
    q = opts["-q"]
    if not q:
        die('needs a question: ask -q "What does the customer want?" input')
    items = pieces(inp, opts.get("-s", ""))
    if not items:
        die(f"no pieces in {inp}")
    size = int(num(opts, "-b") or 20)
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "calls": 0}
    system = ("Answer the question about each numbered item in one short line of plain text. "
              "Reply with one line per item: the item number, a tab, the answer. Nothing else.")
    def run(batch):
        got = by_number(claude(f"Question: {q}\n\nItems:\n{numbered(batch)}", system, usage), len(batch))
        return [(it[0], got.get(n, "")) for n, it in enumerate(batch, 1)]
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
