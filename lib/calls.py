#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Every call fk runs, recorded; and the calls behind any file.

  calls.py begin FN_FILE PID INPUT [OPTION...]   (fk, before each call) prints `run`, or `reuse` and the
                             outputs of the same call done before; waits first if the same call is running
  calls.py record FN_FILE STATUS START INPUT INPUT_TYPE RETURNS OUTPUTS_FILE [OPTION...]   (fk, after each call)
  calls.py log [--since 1h] [--fn F] [--session S] [--running] [--json] [-n N]   (fk log) the log as text
  calls.py why PATH          (fk why PATH)
  calls.py page              (fk log) write the run log page, log.html beside FK_CALLS
  calls.py backfill          read earlier fk calls out of Claude Code's session transcripts
                             into history.jsonl beside FK_CALLS (rewritten each time)

Two calls are the same call when they run the same code (the function and fkit's lib), on the same
input file with the same content, with the same options (a file named in an option counts by its
content too). A running call leaves a note in running/ beside FK_CALLS until it is recorded.

A record is one JSON line in FK_CALLS (default ~/.local/state/fkit/calls.jsonl): the function,
its options, its input and the input's content hash, its outputs and theirs. A file is matched
to the call that made it by content, so moving or renaming it keeps its history. A folder
typed folder/X (leaderboard's folder/metrics) descends from the earlier calls that wrote an X
into it.
"""
from datetime import datetime
import ast, csv, hashlib, html, json, os, re, sqlite3, subprocess, sys, time
from pathlib import Path

CALLS = Path(os.environ.get("FK_CALLS", Path.home() / ".local/state/fkit/calls.jsonl"))
RUNNING = CALLS.with_name("running")       # one note per call in progress, named by fk's pid
HASHES_DB = CALLS.with_name("hashes.sqlite")  # (path, size, mtime_ns) -> sha256 in SQLite WAL (safe across parallel agents)


class HashCache:
    """Concurrency-safe content-hash memo backed by SQLite WAL; buffers new inserts until flush()."""
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), timeout=10.0)
        self._conn.execute("PRAGMA busy_timeout=10000")
        for attempt in range(5):
            try:
                if self._conn.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                    self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA synchronous=NORMAL")
                self._conn.execute(
                    "CREATE TABLE IF NOT EXISTS hashes ("
                    "path TEXT NOT NULL, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, sha TEXT NOT NULL, "
                    "PRIMARY KEY (path, size, mtime_ns))"
                )
                self._conn.commit()
                break
            except sqlite3.OperationalError:
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))
        self._mem = {}
        self._dirty = []

    def get(self, p: str, size: int, mtime_ns: int):
        key = (p, size, mtime_ns)
        if key in self._mem:
            return self._mem[key]
        row = self._conn.execute(
            "SELECT sha FROM hashes WHERE path = ? AND size = ? AND mtime_ns = ?", key
        ).fetchone()
        if row:
            self._mem[key] = row[0]
            return row[0]
        return None

    def put(self, p: str, size: int, mtime_ns: int, sha: str):
        key = (p, size, mtime_ns)
        self._mem[key] = sha
        self._dirty.append((p, size, mtime_ns, sha))

    def flush(self):
        if self._dirty:
            with self._conn:
                self._conn.executemany(
                    "INSERT OR IGNORE INTO hashes (path, size, mtime_ns, sha) VALUES (?, ?, ?, ?)",
                    self._dirty,
                )
            self._dirty.clear()

    def close(self):
        self.flush()
        self._conn.close()


def load_hashes():
    return HashCache(HASHES_DB)


def file_hash(p: Path, memo):
    st = p.stat()
    key = (str(p), st.st_size, st.st_mtime_ns)
    if isinstance(memo, HashCache):
        hit = memo.get(*key)
        if hit is not None:
            return hit
    else:
        sk = f"{p}|{st.st_size}|{st.st_mtime_ns}"
        if sk in memo:
            return memo[sk]
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    digest = h.hexdigest()
    if isinstance(memo, HashCache):
        memo.put(*key, digest)
    else:
        memo[f"{p}|{st.st_size}|{st.st_mtime_ns}"] = digest
    return digest


def content_hash(p: Path, memo):
    if p.is_file():
        return file_hash(p, memo)
    if p.is_dir():               # a folder: its files' names and contents
        h = hashlib.sha256()
        for f in sorted(x for x in p.rglob("*") if x.is_file() and not x.name.startswith(".")):
            h.update(f"{f.relative_to(p)}\0{file_hash(f, memo)}\n".encode())
        return h.hexdigest()
    return None


JEV_USD_PER_TOKEN = 0.042e-6


def cost(outs, since=0.0):
    """Model spend a call left in an output's .json sidecar (decide, ask), in dollars; only a sidecar written during the call."""
    usd = 0.0
    for o in outs:
        try:
            if o.with_suffix(".json").stat().st_mtime < since - 1:
                continue
            u = json.loads(o.with_suffix(".json").read_text()).get("usage", {})
        except (OSError, ValueError, AttributeError):
            continue
        usd += u.get("cost_usd") or (u.get("input_tokens", 0) * JEV_USD_PER_TOKEN if str(u.get("model", "")).startswith("jev") else 0)
    return round(usd, 6)


def record(fn_file, status, start, inp, input_type, returns, outputs_file, *opts):
    memo = load_hashes()
    fn = Path(fn_file)
    is_path = inp != "" and Path(inp).exists()
    src = Path(inp).resolve() if is_path else None
    outs = [Path(l).resolve() for l in Path(outputs_file).read_text().splitlines() if l.strip()]
    outs = [o for o in outs if o.exists()]
    rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "fn": fn.stem, "fn_hash": file_hash(fn, memo)[:16],
           "status": int(status), "seconds": round(time.time() - float(start), 1), "cwd": os.getcwd(),
           "caller": caller(), "session": os.environ.get("CLAUDE_CODE_SESSION_ID", "")[:8], "usd": cost(outs, float(start)),
           "opts": list(opts), "input_type": input_type, "returns": returns,
           "input": str(src) if is_path else inp, "input_is_path": is_path,
           # a folder input is matched by the calls that wrote into it, not hashed whole (it may be all of FK_DATA)
           "input_hash": content_hash(src, memo) if is_path and src.is_file() else None,
           "outputs": [{"path": str(o), "hash": content_hash(o, memo)} for o in outs],
           "key": call_key(fn, inp, opts, memo)}
    CALLS.parent.mkdir(parents=True, exist_ok=True)
    with open(CALLS, "a") as f:
        f.write(json.dumps(rec) + "\n")
    memo.close()
    if os.environ.get("FK_PID"):
        for ext in (".json", ".ended"):
            (RUNNING / f"{os.environ['FK_PID']}{ext}").unlink(missing_ok=True)


LIB_REF = re.compile(r"lib/([\w.-]+\.(?:py|ts|sh))")
TS_IMPORT = re.compile(r"""from\s+["']\./([\w.-]+\.ts)["']""")


def _lib_deps(fn: Path, home: Path):
    """Transitive dependency closure of `fn` inside `home/lib` (plus `fn` and `fk` itself), so editing an
    unrelated helper in lib/ never invalidates cached calls of other functions."""
    lib_dir = home / "lib"
    seen = set()
    queue = [fn.resolve()]
    deps = []
    if (home / "fk").is_file():
        deps.append((home / "fk").resolve())
    while queue:
        cur = queue.pop()
        if cur in seen or not cur.is_file():
            continue
        seen.add(cur)
        deps.append(cur)
        try:
            text = cur.read_text(errors="replace")
        except OSError:
            continue
        for name in LIB_REF.findall(text):
            cand = (lib_dir / name).resolve()
            if cand.is_file() and cand not in seen:
                queue.append(cand)
        if cur.suffix == ".py":
            try:
                tree = ast.parse(text)
                for node in ast.walk(tree):
                    mods = ([a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import)
                            else ([node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module else []))
                    for mod in mods:
                        cand = (lib_dir / f"{mod}.py").resolve()
                        if cand.is_file() and cand not in seen:
                            queue.append(cand)
            except SyntaxError:
                pass
        elif cur.suffix == ".ts":
            for name in TS_IMPORT.findall(text):
                cand = (lib_dir / name).resolve()
                if cand.is_file() and cand not in seen:
                    queue.append(cand)
    return sorted(set(deps))


def code_hash(fn: Path, memo):
    home = Path(__file__).resolve().parent.parent
    files = _lib_deps(fn, home)
    return hashlib.sha256("".join(file_hash(f, memo) for f in files if f.is_file()).encode()).hexdigest()[:16]


EFFECT_HDR = re.compile(r"^#\s*effect:\s*(\S+)", re.I)


def fn_effect(fn: Path) -> str:
    """Header `# effect: pure | network | mutates | nondet` (defaults to pure when omitted)."""
    try:
        for line in fn.read_text(errors="replace").splitlines():
            if not line.startswith("#"):
                if line.strip():
                    break
                continue
            m = EFFECT_HDR.match(line)
            if m:
                return m.group(1).lower()
    except OSError:
        pass
    return "pure"


def call_key(fn: Path, inp, opts, memo):
    """The same-call key, or None when the input is not a file or the function declares a non-pure effect."""
    if fn_effect(fn) != "pure":
        return None
    src = Path(inp)
    if not inp or not src.is_file():
        return None
    norm, it = [], iter(opts)
    for o in it:
        norm.append(o)
        if o.startswith("-") and o[1:].isalpha():
            continue
        q = Path(o)
        prev = norm[-2] if len(norm) > 1 else ""
        try:
            if prev == "-o":
                norm[-1] = str(q.resolve())
            elif q.is_file():
                norm[-1] = f"{q.resolve()}#{file_hash(q, memo)[:16]}"
        except OSError:          # a long value (a list of 77 choices) is no path
            pass
    return hashlib.sha256(json.dumps([code_hash(fn, memo), fn.stem, str(src.resolve()), file_hash(src, memo), norm]).encode()).hexdigest()[:16]


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def running(ending=False):
    """Calls in progress; notes left by calls that died are removed. With ending, also calls that
    finished and are being recorded (fk renames PID.json to PID.ended when the function returns)."""
    out = []
    for f in sorted(RUNNING.glob("*.json")) + (sorted(RUNNING.glob("*.ended")) if ending else []) if RUNNING.exists() else []:
        try:
            r = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if f.suffix == ".json" and alive(r["pid"]) or f.suffix == ".ended" and time.time() - f.stat().st_mtime < 60:
            out.append(r)
        else:
            f.unlink(missing_ok=True)
    return out


def who(r):
    return f"{r.get('session') or r.get('caller', 'you')}"[:4] + " " + Path(r.get("cwd", "/")).name


def ago(t):
    s = time.time() - (t if isinstance(t, (int, float)) else time.mktime(time.strptime(t, "%Y-%m-%dT%H:%M:%S")))
    return f"{s:.0f}s" if s < 60 else f"{s / 60:.0f}m" if s < 3600 else f"{s / 3600:.0f}h" if s < 86400 else f"{s / 86400:.0f}d"


def begin(fn_file, pid, inp, *opts):
    memo = load_hashes(); fn = Path(fn_file)
    key = call_key(fn, inp, opts, memo)
    memo.flush()
    fresh = os.environ.get("FK_FRESH") == "1"
    note = {"pid": int(pid), "start": time.time(), "fn": fn.stem, "opts": list(opts), "input": str(Path(inp).resolve()) if inp and Path(inp).exists() else inp,
            "cwd": os.getcwd(), "key": key, "caller": caller(), "session": os.environ.get("CLAUDE_CODE_SESSION_ID", "")[:8]}
    if key and not fresh:
        waited = False
        while True:
            same = [r for r in running(ending=True) if r.get("key") == key and r["pid"] != int(pid)]
            if not same:
                break
            if not waited:
                r = same[0]
                print(f"waiting: the same call is running ({who(r)}, started {ago(r['start'])} ago)", file=sys.stderr)
                waited = True
            time.sleep(0.5)
        for c in reversed(load_calls()):
            if c.get("key") == key and c["status"] == 0 and c["outputs"] and all(
                    Path(o["path"]).exists() and content_hash(Path(o["path"]), memo) == o["hash"] for o in c["outputs"]):
                rec = dict(c, time=time.strftime("%Y-%m-%dT%H:%M:%S"), seconds=0, usd=0, status=0, reused=c["time"],
                           caller=note["caller"], session=note["session"], cwd=note["cwd"])
                with open(CALLS, "a") as f:
                    f.write(json.dumps(rec) + "\n")
                print(f"reuse\t{ago(c['time'])} ago, {who(c)}")
                for o in c["outputs"]:
                    print(rel(o["path"]))
                return
    RUNNING.mkdir(parents=True, exist_ok=True)
    (RUNNING / f"{pid}.json").write_text(json.dumps(note))
    print("run")


def caller():
    return os.environ.get("AI_AGENT", "").split("_")[0] or ("claude-code" if os.environ.get("CLAUDECODE") else "") or "you"


def rel(p, base=None):
    p = str(p); here = (base or os.getcwd()) + os.sep; home = str(Path.home())
    return p[len(here):] if p.startswith(here) else "~" + p[len(home):] if p.startswith(home) else p


def cpu_of(pids):
    """Each pid's CPU %, its descendants included."""
    try:
        rows = [l.split() for l in subprocess.run(["ps", "-Ao", "pid=,ppid=,%cpu="], capture_output=True, text=True).stdout.splitlines()]
    except OSError:
        return {}
    kids, cpu = {}, {}
    for r in rows:
        if len(r) == 3:
            kids.setdefault(int(r[1]), []).append(int(r[0])); cpu[int(r[0])] = float(r[2])
    def tree(p):
        return cpu.get(p, 0) + sum(tree(k) for k in kids.get(p, []))
    return {p: tree(p) for p in pids}


def since_secs(s):
    m = re.fullmatch(r"(\d+)([smhd])", s or "")
    if not m:
        sys.exit(f"--since takes a span like 30m, 2h, 7d (got {s})")
    return int(m[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m[2]]


def log_text(*args):
    a = list(args); flag = lambda k: k in a and not a.remove(k)
    def val(k, d=None):
        if k in a:
            i = a.index(k); v = a[i + 1] if i + 1 < len(a) else None; del a[i:i + 2]; return v
        return d
    js, only_running = flag("--json"), flag("--running")
    span, fn, sess, n = val("--since", "24h"), val("--fn"), val("--session"), int(val("-n", "20"))
    if a:
        sys.exit(f"fk log: unknown {' '.join(a)} (fk log [--since 24h] [--fn F] [--session S] [--running] [--json] [-n 20])")
    cut = time.time() - since_secs(span)
    keep = lambda r: (not fn or r["fn"] == fn) and (not sess or (r.get("session") or "").startswith(sess))
    now = [dict(r, status="running") for r in running() if keep(r)]
    done = [] if only_running else [c for c in load_calls() if keep(c) and time.mktime(time.strptime(c["time"], "%Y-%m-%dT%H:%M:%S")) >= cut]
    if js:
        for r in done[-n:] + now:
            print(json.dumps(r))
        return
    cpu = cpu_of([r["pid"] for r in now])
    sessions = {c.get("session") or c.get("caller") for c in done + now}
    usd = sum(c.get("usd") or 0 for c in done)
    k = len(now) if only_running else len(done)
    head = f"{'running now' if only_running else 'last ' + span}: {k} call{'s' if k != 1 else ''}, {len(sessions)} session{'s' if len(sessions) != 1 else ''}"
    if now and not only_running:
        head += f", {len(now)} running"
    if usd >= 0.005:
        head += f", ${usd:.2f}"
    if len(done) > n:
        head += f" (latest {n}; -n for more)"
    print(head)
    def cmd(r):
        # the input first (fk takes options on either side), so a cut drops options, not what it ran on
        # paths relative to the folder the call ran in, which the next column names
        b = r.get("cwd")
        parts = [r["fn"]] + ([rel(r["input"], b)] if r.get("input") else []) + [rel(o, b) if "/" in o else o for o in r["opts"]]
        s = " ".join(parts)
        return s if len(s) <= 34 else s[:33] + "…"
    shown = done[-n:] + now
    paid = any((r.get("usd") or 0) >= 0.005 for r in shown)      # a cost column only when something cost
    for r in shown:
        st = "running" if r["status"] == "running" else "reuse" if r.get("reused") else "done" if r["status"] == 0 else f"exit {r['status']}"
        if st == "running":
            tail = f"{ago(r['start']):>4}  cpu {cpu.get(r['pid'], 0):.0f}%"
        else:
            outs = r.get("outputs") or []
            o = f"→ {rel(outs[0]['path'], r.get('cwd'))}" + (f" +{len(outs) - 1}" if len(outs) > 1 else "") if outs else ""
            took = f"{ago(r['reused'])} ago" if r.get("reused") else f"{r.get('seconds', 0):.0f}s"
            usd = ('$%.2f' % r['usd'] if (r.get('usd') or 0) >= 0.005 else '') if paid else None
            tail = f"{took:>7}  " + (f"{usd:>5}  " if usd is not None else "") + o
        print(f"{st:<8} {cmd(r):<34} {who(r):<14}{tail}".rstrip())


def load_calls():
    if not CALLS.exists():
        return []
    return [json.loads(l) for l in CALLS.read_text().splitlines() if l.strip()]


def why(path):
    calls, memo = load_calls(), load_hashes()
    by_hash, by_path = {}, {}
    for i, c in enumerate(calls):            # later calls win
        for o in c["outputs"]:
            if o["hash"]:
                by_hash[o["hash"]] = i
            by_path[o["path"]] = i

    def maker(p: Path, h=None):
        h = h or (content_hash(p, memo) if p.exists() else None)
        if h and h in by_hash:
            return by_hash[h]
        return by_path.get(str(p.resolve()))

    def children(i):
        c = calls[i]
        if not c["input_is_path"]:
            return []
        src = Path(c["input"])
        j = maker(src, c["input_hash"]) if c["input_hash"] else by_path.get(str(src))
        if j is not None and j < i:
            return [(src, j)]
        t = c.get("input_type", "")
        if src.is_dir() and t.startswith("folder/"):
            # folder/X: per file, the latest earlier call that wrote an X inside this folder
            want = t.split("/")[1]
            found = {}
            for k, d in enumerate(calls[:i]):
                if d["returns"].split("/")[-1] != want:
                    continue
                for o in d["outputs"]:
                    if o["path"].startswith(str(src) + os.sep):
                        found[o["path"]] = k
            return sorted((Path(p), k) for p, k in found.items())
        return [(src, None)]

    seen = {}
    def show(p: Path, i, pre, last, top=False):
        branch = "" if top else ("└─ " if last else "├─ ")
        name = p.name or str(p)
        if i is None:
            print(f"{pre}{branch}{name}")
            return
        c = calls[i]
        line = " ".join([c["fn"], *c["opts"], *([] if c["input_is_path"] else [c["input"]])])
        if i in seen:
            print(f"{pre}{branch}{name}  ←  {line}  (as above)")
            return
        seen[i] = True
        print(f"{pre}{branch}{name}  ←  {line}")
        kids = children(i)
        nxt = pre + ("" if top else ("   " if last else "│  "))
        for n, (q, j) in enumerate(kids):
            show(q, j, nxt, n == len(kids) - 1)

    p = Path(path).expanduser()
    i = maker(p)
    if i is None:
        sys.exit(f"no recorded call made {path}")
    show(p, i, "", True, top=True)
    memo.close()


# ---- history from before calls were recorded ----------------------------------------------------
HISTORY = CALLS.with_name("history.jsonl")
# Commands, outputs or folders matching any line of this file (a regex per line) are never read from transcripts.
PRIVATE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "fkit" / "private"
try:
    _pats = [l.strip() for l in PRIVATE.read_text().splitlines() if l.strip() and not l.startswith("#")]
except OSError:
    _pats = []
SKIP = re.compile("|".join(f"(?:{p})" for p in _pats) if _pats else r"(?!)", re.I)


def backfill():
    """Every Bash command in ~/.claude/projects that ran an fk function, with what it printed.
    An output is a printed line, or an -o value, that names a file still on disk."""
    fdir = Path(__file__).resolve().parent.parent / "functions"
    names = sorted({f.stem for f in fdir.glob("*.sh")}, key=len, reverse=True)
    alt = "|".join(map(re.escape, names))
    via_fk = re.compile(rf"(?:\bfk(?:\.sh)?\s+|fkit/bin/)({alt})(?![\w./-])")
    bare = re.compile(rf"(?:^|[|;&(]\s*|\n\s*)({alt})(?![\w./-])")    # only once fkit/bin is on PATH
    heredoc = re.compile(r"<<-?\s*'?(\w+)'?.*?\n\1\b", re.S)
    def invoked(cmd):
        cmd = heredoc.sub("", cmd)
        found = [m.group(1) for m in via_fk.finditer(cmd)]
        if "fkit/bin" in cmd:
            found += [m.group(1) for m in bare.finditer(cmd)]
        return list(dict.fromkeys(found))
    recs = []
    for f in sorted(Path.home().glob(".claude/projects/*/*.jsonl")):
        if SKIP.search(str(f)):              # a project folder named by a private pattern
            continue
        uses = {}
        for line in open(f, errors="replace"):
            if '"tool_' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            content = (d.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and b.get("name") == "Bash":
                    cmd = (b.get("input") or {}).get("command", "")
                    if "fk" in cmd and invoked(cmd) and not SKIP.search(cmd) and not SKIP.search(d.get("cwd") or ""):
                        uses[b.get("id")] = (d.get("timestamp"), d.get("cwd") or "/", cmd, d.get("sessionId", ""))
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses:
                    ts, cwd, cmd, sid = uses.pop(b["tool_use_id"])
                    r = b.get("content")
                    if isinstance(r, list):
                        r = "\n".join(x.get("text", "") for x in r if isinstance(x, dict))
                    r = r or ""
                    if SKIP.search(r) or not ts or "was denied" in r[:300]:
                        continue
                    cands = [l.strip()[8:] if l.strip().startswith("output: ") else l.strip() for l in r.splitlines()]
                    cands += re.findall(r"(?:^|\s)-o\s+(\S+)", cmd)
                    outs = []
                    for c in cands:
                        c = c.strip("'\"")
                        if not c or len(c) > 300 or (" " in c and not c.startswith("/")):
                            continue
                        q = Path(os.path.expanduser(c)) if c.startswith(("/", "~")) else Path(cwd) / c
                        try:
                            if q.exists() and q.resolve() != Path(cwd).resolve() and q.suffix != ".sh" and str(q.resolve()) not in outs:
                                outs.append(str(q.resolve()))
                        except OSError:
                            pass
                    fns = invoked(cmd)
                    when = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%dT%H:%M:%S")
                    err = b.get("is_error") or r.startswith("Exit code")
                    recs.append({"time": when, "fn": " | ".join(fns), "command": cmd, "cwd": cwd,
                                 "caller": "claude-code", "session": sid[:8], "status": 1 if err else 0,
                                 "note": "\n".join(r.strip().splitlines()[-6:])[:600],
                                 "outputs": [{"path": o, "hash": None} for o in outs], "opts": [], "input": "",
                                 "input_is_path": False, "backfill": True})
    recs.sort(key=lambda r: r["time"])
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text("".join(json.dumps(r) + "\n" for r in recs))
    return len(recs)




# ---- the feed ----------------------------------------------------------------------------------
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
VIDEOS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
THUMBS = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "fkit" / "thumbs"
e = html.escape
WHO = {"you": ("You", "#3d7eff", "Y"), "claude-code": ("Claude Code", "#d97757", "CC")}


def size(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


class Thumbs:
    """A first-frame JPEG per video, cached by path and mtime; a few new ones per page build."""
    def __init__(self, budget=60):
        self.budget = budget
        THUMBS.mkdir(parents=True, exist_ok=True)

    def __call__(self, v: Path):
        st = v.stat()
        t = THUMBS / (hashlib.sha1(f"{v}|{st.st_mtime_ns}".encode()).hexdigest()[:20] + ".jpg")
        if not t.exists() and self.budget > 0:
            self.budget -= 1
            try:
                subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-i", str(v), "-frames:v", "1", "-vf", "scale=360:-2", str(t)],
                               timeout=20, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
        return t if t.exists() else None


def media(p: Path, thumb, small=False):
    u = p.as_uri()
    if p.suffix.lower() in IMAGES:
        return f'<a class="m" href="{u}"><img src="{u}" loading="lazy"></a>'
    t = thumb(p)
    poster = f' poster="{t.as_uri()}"' if t else ""
    if small:
        return f'<a class="m vid" href="{u}">' + (f'<img src="{t.as_uri()}" loading="lazy">' if t else f"<span>{e(p.name)}</span>") + "</a>"
    if t:                                       # a still with a play button; the video loads on click
        return (f'<a class="m play" href="{u}" onclick="this.outerHTML=\'<video src={u} controls autoplay></video>\';return false">'
                f'<img src="{t.as_uri()}" loading="lazy"><span>▶</span></a>')
    return f'<video src="{u}" controls preload="metadata"></video>'


def view(p: Path, thumb, src=None):
    """What came out, as a picture where there is one."""
    if not p.exists():
        return ""
    ext = p.suffix.lower()
    if p.is_dir():
        files = sorted(x for x in p.iterdir() if not x.name.startswith("."))
        vis = [x for x in files if x.suffix.lower() in IMAGES | VIDEOS]
        if vis:
            step = max(1, len(vis) // 9)
            grid = "".join(media(x, thumb, small=True) for x in vis[::step][:9])
            return f'<div class="grid">{grid}</div><p class="dim">{len(files)} files in {e(p.name)}</p>'
        return f'<p class="dim">{len(files)} files: ' + e(", ".join(x.name for x in files[:5])) + (" …" if len(files) > 5 else "") + "</p>"
    if ext in IMAGES | VIDEOS:
        return media(p, thumb)
    if ext in (".csv", ".tsv"):
        try:
            with open(p, newline="") as f:
                rows = list(csv.reader(f, delimiter="\t" if ext == ".tsv" else ","))
        except (OSError, UnicodeDecodeError, csv.Error):
            return f'<p class="dim">{size(p.stat().st_size)}</p>'
        head, body = (rows[0], rows[1:]) if rows else ([], [])
        extra, total = "", len(rows) - 1 if rows else 0
        if "answer" in head:                    # a decision's table: the rarest answers first, where the news is
            k = head.index("answer"); n = {}
            for r in body:
                n[r[k] if k < len(r) else ""] = n.get(r[k] if k < len(r) else "", 0) + 1
            body = sorted(body, key=lambda r: n.get(r[k] if k < len(r) else "", 0))
            extra = " · " + " · ".join(f"{a} {c}" for a, c in sorted(n.items(), key=lambda x: -x[1]))
            text = _texts(src)                  # what was judged, beside its answer
            if text and "id" in head:
                i = head.index("id")
                head = head[:1] + ["text"] + head[1:]
                body = [r[:1] + [text.get(r[i], "")] + r[1:] for r in body[:4]]
        cell = lambda v: e(v if len(v) <= 36 else v[:33] + "…")
        t = "<tr>" + "".join(f"<th>{cell(h)}</th>" for h in head[:8]) + "</tr>"
        t += "".join("<tr>" + "".join(f"<td>{cell(v)}</td>" for v in r[:8]) + "</tr>" for r in body[:4])
        return f'<div class="tbl"><table>{t}</table></div><p class="dim">{total} rows{e(extra)}</p>'
    if ext == ".json":
        try:
            txt = p.read_text()[:400]
        except (OSError, UnicodeDecodeError):
            txt = ""
        return f"<pre>{e(txt)}</pre>"
    return f'<p class="dim">{e(p.name)} · {size(p.stat().st_size)}</p>'


def _texts(src):
    """{id: text} from a CSV input with a text column (ids as decide numbers them: the id column, else the row)."""
    try:
        with open(src, newline="") as f:
            rows = list(csv.DictReader(f))
    except (OSError, TypeError, UnicodeDecodeError, csv.Error):
        return {}
    if not rows or "text" not in rows[0]:
        return {}
    return {(r.get("id") or str(n)): r["text"] for n, r in enumerate(rows)}


def page(limit=None):
    live = load_calls()
    first = live[0]["time"] if live else "9999"
    hist = []
    if HISTORY.exists():                        # transcripts, up to where live recording took over
        seen = {o["path"] for c in live for o in c["outputs"]}
        start = datetime.fromisoformat(first) .timestamp() - 300 if live else 1e12
        hist = [r for r in map(json.loads, HISTORY.read_text().splitlines())
                if datetime.fromisoformat(r["time"]).timestamp() < start and not seen & {o["path"] for o in r["outputs"]}]
    calls = sorted(hist + live, key=lambda c: c["time"])
    made = {}                                   # output path or hash -> the calls that made it, in order
    for i, c in enumerate(calls):
        for o in c["outputs"]:
            for k in {o["path"], o.get("hash")} - {None}:
                made.setdefault(k, []).append(i)
    def maker(key, i):
        return max((j for j in made.get(key, []) if j < i), default=None)
    thumb, cards, counts = Thumbs(), [], {}
    for i in range(len(calls) - 1, -1, -1):
        c = calls[i]
        who, color, mono = WHO.get(c.get("caller", ""), (c.get("caller", "?"), "#888", c.get("caller", "?")[:2].upper()))
        fns = c["fn"].split(" | ")
        for f in fns:
            counts[f] = counts.get(f, 0) + 1
        outs = [Path(o["path"]) for o in c["outputs"]]
        what = " → ".join(f"<b>{e(f)}</b>" for f in fns) if len(fns) > 1 else f"<b>{e(fns[0])}</b>"
        if c.get("backfill"):
            cmd = c["command"].strip()
            detail = f'<code>{e(cmd if len(cmd) < 220 else cmd[:217] + "…")}</code>'
        else:
            src = c["input"]
            j = maker(src, i)
            if j is None and c.get("input_hash"):
                j = maker(c["input_hash"], i)
            frm = f' <a class="from" href="#c{j}">from {e(calls[j]["fn"])}</a>' if j is not None else ""
            name = e(Path(src).name) if c.get("input_is_path") else e(src)
            detail = f'<code>{e(" ".join(c["opts"]))} {name}</code>{frm}'
        made_txt = ", ".join(f'<a href="{o.as_uri()}">{e(o.name)}</a>' for o in outs if o.exists())
        meta = [f'{c["seconds"]} s'] if c.get("seconds") is not None else []
        if c.get("usd"):
            meta.append(f'${c["usd"]:.3f}')
        bad = c.get("status", 0) != 0
        src = c["input"] if c.get("input_is_path") else None
        views = "".join(v for v in (view(o, thumb, src) for o in outs[:2]) if v)
        note = "" if views or not c.get("note") else f'<pre class="note">{e(c["note"])}</pre>'
        key = (c["fn"], c.get("session"), c.get("caller"), c["time"][:10])
        if not views and cards and cards[-1][0] == key and cards[-1][2]:
            cards[-1][3] += 1                   # a run of repeats with nothing to see: one card, counted
            continue
        cards.append([key, None, not views, 1, f"""<article id="c{i}" data-fn="{e(' '.join(fns))}" data-who="{e(c.get('caller',''))}" data-text="{e((c.get('command') or ' '.join(c['opts']) + ' ' + c['input']).lower()[:400])}">
<div class="av" style="background:{color}">{e(mono)}</div>
<div class="body"><div class="head"><span><b>{e(who)}</b> ran {what}{' <span class="bad">failed</span>' if bad else ''}</span>
<time data-t="{c['time']}">{c['time'][11:16]}</time></div>
<div class="detail">{detail}{(' → ' + made_txt) if made_txt else ''}</div>
{views}{note}
<div class="foot">{' · '.join(meta + [e(Path(c.get('cwd') or '').name)])}{' · from a session transcript' if c.get('backfill') else ''}@@MORE@@</div></div></article>"""])
        if limit and len(cards) >= limit:
            break
    chips = "".join(f'<button data-f="{e(f)}">{e(f)} <span>{n}</span></button>' for f, n in sorted(counts.items(), key=lambda x: -x[1])[:14])
    body = "\n".join(h.replace("@@MORE@@", f" · {n} runs like this" if n > 1 else "") for _, _, _, n, h in cards) or '<p class="dim">No calls yet. Every fk function you or an agent runs shows up here.</p>'
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>fkit</title>
<style>
:root{{color-scheme:light dark;--bg:#f2f3f5;--card:#fff;--ink:#1d1f23;--dim:#7a7f87;--line:#e3e5e8;--acc:#3d7eff}}
@media(prefers-color-scheme:dark){{:root{{--bg:#111214;--card:#1c1d20;--ink:#ececee;--dim:#8d929a;--line:#2c2e33}}}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.4 -apple-system,BlinkMacSystemFont,system-ui,sans-serif}}
header{{position:sticky;top:0;z-index:2;background:var(--bg);padding:14px 14px 8px;max-width:640px;margin:0 auto}}
h1{{font-size:20px;margin:0 0 10px;letter-spacing:-.3px}} h1 span{{color:var(--dim);font-weight:400;font-size:14px;margin-left:6px}}
.bar{{display:flex;gap:6px;overflow-x:auto;padding-bottom:4px;scrollbar-width:none}}
.bar button{{flex:none;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:99px;padding:4px 11px;font:inherit;font-size:13px;cursor:pointer}}
.bar button span{{color:var(--dim)}} .bar button.on{{background:var(--acc);border-color:var(--acc);color:#fff}} .bar button.on span{{color:#fffc}}
input{{width:100%;margin:0 0 8px;padding:8px 12px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--ink);font:inherit}}
main{{max-width:640px;margin:0 auto;padding:0 14px 40px}}
article{{display:flex;gap:12px;background:var(--card);border-radius:14px;padding:14px;margin:10px 0;box-shadow:0 1px 2px #0000000d}}
article:target{{outline:2px solid var(--acc)}}
.av{{flex:none;width:40px;height:40px;border-radius:50%;color:#fff;display:grid;place-items:center;font-weight:600;font-size:14px}}
.body{{min-width:0;flex:1}} .head{{display:flex;justify-content:space-between;gap:8px}} time,.dim,.foot{{color:var(--dim);font-size:13px}}
.detail{{margin:3px 0 0;font-size:13px;color:var(--dim);overflow-wrap:anywhere}} .detail a,.from{{color:var(--acc);text-decoration:none}}
code{{font:12px ui-monospace,Menlo,monospace;color:var(--ink)}} .bad{{color:#e5484d;font-weight:600}}
.m img,video{{display:block;max-width:100%;max-height:340px;border-radius:10px;margin-top:10px;background:#000}}
.play{{position:relative;display:block}} .play span{{position:absolute;left:50%;top:50%;transform:translate(-50%,-40%);width:54px;height:54px;border-radius:50%;background:#000a;color:#fff;display:grid;place-items:center;font-size:20px;padding-left:4px}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:10px;border-radius:10px;overflow:hidden}}
.grid .m img{{margin:0;border-radius:0;width:100%;aspect-ratio:16/10;object-fit:cover;max-height:none}}
.grid .vid{{position:relative}} .grid .vid::after{{content:"▶";position:absolute;right:6px;bottom:4px;color:#fff;font-size:11px;text-shadow:0 0 3px #000}}
.grid .vid span{{display:block;padding:8px;font-size:11px}}
.tbl{{overflow-x:auto;margin-top:10px}} table{{border-collapse:collapse;font-size:12px}} td,th{{border-bottom:1px solid var(--line);padding:3px 8px;text-align:left;white-space:nowrap}}
pre{{margin:10px 0 0;font:12px/1.4 ui-monospace,Menlo,monospace;white-space:pre-wrap;max-height:130px;overflow:hidden;background:var(--bg);padding:8px 10px;border-radius:8px}}
.foot{{margin-top:8px}} p{{margin:6px 0 0}}
</style></head><body><header><h1>fkit<span>{len(calls)} runs</span></h1>
<input placeholder="Search runs" id="q"><div class="bar"><button class="on" data-f="">All</button><button data-w="you">You</button><button data-w="claude-code">Agents</button>{chips}</div></header>
<main>{body}</main>
<script>
const ago=t=>{{const s=(Date.now()-new Date(t))/1000;return s<60?'now':s<3600?Math.floor(s/60)+'m':s<86400?Math.floor(s/3600)+'h':s<604800?Math.floor(s/86400)+'d':new Date(t).toLocaleDateString(undefined,{{month:'short',day:'numeric'}})}};
const tick=()=>document.querySelectorAll('time').forEach(x=>x.textContent=ago(x.dataset.t));tick();setInterval(tick,30000);
let f='',w='',q='';const apply=()=>document.querySelectorAll('article').forEach(a=>a.style.display=
 (!f||a.dataset.fn.split(' ').includes(f))&&(!w||a.dataset.who==w)&&(!q||a.dataset.text.includes(q)||a.dataset.fn.includes(q))?'':'none');
document.querySelectorAll('.bar button').forEach(b=>b.onclick=()=>{{
 if(b.dataset.w!==undefined){{w=w==b.dataset.w?'':b.dataset.w}}else{{f=b.dataset.f==f?'':b.dataset.f}}
 document.querySelectorAll('.bar button').forEach(x=>x.classList.toggle('on',x.dataset.w!==undefined?x.dataset.w==w:(x.dataset.f||'')==f));apply()}});
document.getElementById('q').oninput=e=>{{q=e.target.value.toLowerCase();apply()}};
setInterval(()=>{{if(scrollY<40&&!f&&!w&&!q&&![...document.querySelectorAll('video')].some(v=>!v.paused))location.reload()}},8000);
</script></body></html>"""
    dest = CALLS.with_name("log.html")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp"); tmp.write_text(doc); tmp.replace(dest)
    return dest


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:] or [""]
    if cmd == "record":
        record(*rest)
    elif cmd == "begin":
        begin(*rest)
    elif cmd == "log":
        log_text(*rest)
    elif cmd == "why" and len(rest) == 1:
        why(rest[0])
    elif cmd == "backfill":
        print(f"{backfill()} earlier calls")
    elif cmd == "page":
        print(page())
    else:
        sys.exit(__doc__)
