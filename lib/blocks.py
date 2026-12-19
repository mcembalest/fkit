#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Every block of code an agent ran on this machine, as a typed application: what it read, what it made.

  blocks.py list [--since 24h] [--all] [--json] [-n N]   blocks that made or failed something (--all: every block)
  blocks.py show ID                      one block: its command, inputs, outputs, signature
  blocks.py scripts [-n N]               scripts blocks wrote and ran again, outside any repository: functions without a name
  blocks.py keep SCRIPT NAME             make one a function (functions/NAME.sh, header read from its runs)
  blocks.py why PATH                     the blocks that made a file, and what they read

A block is one Bash command from a Claude Code session or subagent (~/.claude/projects). It is read
from the transcript, so it needs no setup and covers what ran before fkit did. Its inputs are the
files it names that existed before it started, less programs (python3.11, bash) and folders it only cd'd
into; its outputs are the files it names (in the command,
after > or -o, or in what it printed) that it wrote while it ran. Each is typed as fk types paths
(csv, parquet, json, image, video, dataset, model, folder, file), so a block has a signature:
`csv|json -> image`.

Blocks are cached in blocks.jsonl beside FK_CALLS; each transcript is read once, from where the last
read stopped. Transcripts and commands matching ~/.config/fkit/private are skipped.
"""
from datetime import datetime
import json, os, re, shlex, sys, time
from pathlib import Path

STATE = Path(os.environ.get("FK_CALLS", Path.home() / ".local/state/fkit/calls.jsonl")).parent
CACHE, OFFSETS = STATE / "blocks.jsonl", STATE / "blocks.offsets.json"
PROJECTS = Path(os.environ.get("FK_TRANSCRIPTS", Path.home() / ".claude/projects"))
PRIVATE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "fkit" / "private"
try:
    _pats = [l.strip() for l in PRIVATE.read_text().splitlines() if l.strip() and not l.startswith("#")]
except OSError:
    _pats = []
SKIP = re.compile("|".join(f"(?:{p})" for p in _pats) if _pats else r"(?!)", re.I)

TYPES = {"csv": "csv", "tsv": "csv", "parquet": "parquet", "json": "json", "jsonl": "jsonl", "npz": "dataset",
         "model": "model", "md": "text/md", "txt": "text/txt", "html": "html", "pdf": "pdf", "py": "code/py",
         "ts": "code/ts", "sh": "code/sh", "tex": "tex", "svg": "image", "gif": "image/gif"}
TYPES |= {e: f"code/{e}" for e in ("js", "rs", "go", "c", "cc", "cpp", "h", "java", "swift", "zig", "tla", "tf")}
TYPES |= {"toml": "config", "yaml": "config", "yml": "config", "log": "text/log"}
TYPES |= {e: "image" for e in ("png", "jpg", "jpeg", "webp", "heic")} | {e: "video" for e in ("mp4", "mov", "m4v", "mkv", "webm")}


def ftype(p: Path) -> str:
    if p.is_dir():
        return "folder"
    return TYPES.get(p.suffix.lower().lstrip("."), "file")


def ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


WRITES = re.compile(r"(?:>>?|\btee(?:\s+-a)?|\s-o|--out(?:put)?(?:=|\s))\s*['\"]?([^\s'\";|&<>]+)")
TOKEN = re.compile(r"[\w~./@+-]*[/.][\w~./@+-]*")


def candidates(cmd: str, out: str):
    """Words in the command or the output that may name files, and the ones the command writes to."""
    body = re.sub(r"<<-?\s*'?(\w+)'?.*?\n\1\b", "", cmd, flags=re.S)       # a heredoc's text is code, not paths
    writes = set(WRITES.findall(body))
    words = set(TOKEN.findall(body)) | writes
    for l in out.splitlines()[:400]:
        l = l.strip()
        if l.startswith("output: "):
            l = l[8:]
        if 0 < len(l) < 300 and " " not in l:
            words.add(l)
        words |= set(TOKEN.findall(l)) if len(l) < 300 else set()
    return words, writes


def resolve(w: str, cwd: str):
    w = w.strip("'\"(),:;")
    if not w or w.startswith(("-", "http", "git@")) or w in (".", "..", "/"):
        return None
    p = Path(os.path.expanduser(w)) if w.startswith(("/", "~")) else Path(cwd) / w
    try:
        p = p.resolve()
        return p if p.exists() and p != Path(cwd).resolve() and p != Path.home() else None
    except (OSError, RuntimeError, ValueError):
        return None


CD = re.compile(r"(?:^|[;&|(]\s*|\n\s*)cd\s+['\"]?([^\s'\";&|)]+)")


def program(p: Path) -> bool:
    """An executable with no data type (python3.11, /bin/bash, a built binary): what ran, not what was read."""
    return p.is_file() and os.access(p, os.X_OK) and ftype(p) == "file"


def dirs(r: dict) -> list[Path]:
    """The folders a block ran in: its cwd and every folder it cd'd into."""
    return [Path(r["cwd"]).resolve()] + [q for w in CD.findall(r["command"]) if (q := resolve(w, r["cwd"])) and q.is_dir()]


def clean(r: dict) -> dict:
    """Drop inputs that are not data: programs, and folders the block only changed into."""
    cds = {q for w in CD.findall(r["command"]) if (q := resolve(w, r["cwd"]))}
    rest = CD.sub(" ", r["command"])
    for k in list(r.get("inputs", {})):
        q = Path(k)
        if program(q) or q in cds and k not in rest and os.path.relpath(k, r["cwd"]) not in rest:
            del r["inputs"][k]
    return r


def typed(r: dict) -> dict:
    """Fill a finished block's inputs and outputs from the files it names, as they are on disk now."""
    words, writes = candidates(r["command"], r.pop("out", ""))
    ins, outs = {}, {}
    bases = [str(d) for d in dirs(r)]
    find = lambda w: next((q for b in reversed(bases) if (q := resolve(w, b))), None)   # relative to the latest cd first
    w_paths = {find(w) for w in writes} - {None}
    for w in words:
        p = find(w)
        if p is None or (p.is_dir() and p not in w_paths and len(list(p.parts)) < 4):
            continue
        try:
            m = p.stat().st_mtime
        except OSError:
            continue
        if not (p.is_file() or p.is_dir()):        # /dev/null, sockets
            continue
        if p.is_dir():                             # a folder counts as made only when the block created it
            m = getattr(p.stat(), "st_birthtime", m)
        made = r["start"] <= m <= r["end"] + 2 or p in w_paths and m >= r["start"]
        (outs if made else ins if m < r["start"] else {})[str(p)] = ftype(p)
    for o in outs:
        ins.pop(o, None)
    r["inputs"], r["outputs"] = ins, outs
    return clean(r)


def fk_names():
    return {f.stem for f in (Path(__file__).resolve().parent.parent / "functions").glob("*.sh")}


def read_new():
    """Read what was added to the transcripts since the last read; return every cached block."""
    STATE.mkdir(parents=True, exist_ok=True)
    try:
        offs = json.loads(OFFSETS.read_text())
    except (OSError, ValueError):
        offs = {}
    pending, new = offs.pop("_pending", {}), []
    names = fk_names()
    calls = re.compile(r"(?:^|[|;&(]\s*|\n\s*|\bfk\s+)(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")(?![\w./-])") if names else None
    files = sorted(PROJECTS.glob("*/*.jsonl")) + sorted(PROJECTS.glob("*/*/subagents/*.jsonl"))
    for f in files:
        if SKIP.search(str(f)):
            continue
        key, size = str(f), f.stat().st_size
        at = offs.get(key, 0)
        if size <= at:
            continue
        with open(f, "rb") as fh:
            fh.seek(at)
            data = fh.read()
        cut = data.rfind(b"\n") + 1                     # an unfinished last line is read next time
        offs[key] = at + cut
        for line in data[:cut].decode(errors="replace").splitlines():
            if '"Bash"' not in line and '"tool_result"' not in line:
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
                    inp = b.get("input") or {}
                    cmd, cwd = inp.get("command", ""), d.get("cwd") or "/"
                    if SKIP.search(cmd) or SKIP.search(cwd) or "timestamp" not in d:
                        continue
                    pending[b["id"]] = {"id": b["id"][-8:], "start": ts(d["timestamp"]), "session": (d.get("sessionId") or "")[:8],
                                        "agent": d.get("agentId") or "", "cwd": cwd, "command": cmd,
                                        "what": inp.get("description", ""), "background": bool(inp.get("run_in_background")),
                                        "transcript": key}
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in pending and "timestamp" in d:
                    r = pending.pop(b["tool_use_id"])
                    res = d.get("toolUseResult") if isinstance(d.get("toolUseResult"), dict) else {}
                    text = b.get("content")
                    if isinstance(text, list):
                        text = "\n".join(x.get("text", "") for x in text if isinstance(x, dict))
                    out = res.get("stdout") or text or ""
                    if SKIP.search(out):
                        continue
                    r["end"] = ts(d["timestamp"])
                    r["status"] = 1 if b.get("is_error") else 0
                    r["note"] = "\n".join(out.strip().splitlines()[-3:])[:300]
                    r["fns"] = list(dict.fromkeys(calls.findall(re.sub(r"<<-?\s*'?(\w+)'?.*?\n\1\b", "", r["command"], flags=re.S)))) if calls else []
                    r["out"] = out
                    new.append(typed(r))
    if new:
        with open(CACHE, "a") as fh:
            fh.write("".join(json.dumps(r) + "\n" for r in new))
    offs["_pending"] = {k: v for k, v in pending.items() if time.time() - v["start"] < 86400}
    OFFSETS.write_text(json.dumps(offs))
    done = sorted((clean(json.loads(l)) for l in CACHE.read_text().splitlines()), key=lambda r: r["end"]) if CACHE.exists() else []
    return done, list(offs["_pending"].values())


def running(pend):
    """Blocks started and not answered whose transcript has nothing after them: still running."""
    out = []
    for r in pend:
        try:
            if Path(r["transcript"]).stat().st_mtime <= r["start"] + 5:
                out.append(r)
        except OSError:
            pass
    return out


def sig(r) -> str:
    i = "|".join(sorted(set(r["inputs"].values()))) or "-"
    o = "|".join(sorted(set(r["outputs"].values()))) or "text"
    return f"{i} -> {o}"


def homeless(p: str) -> bool:
    """A file in no git repository: a scratchpad's or /tmp's script, gone when they are cleared."""
    for d in Path(p).parents:
        if (d / ".git").exists():
            return False
    return True


def scripts(done):
    """Code files blocks wrote and later ran, each with what its runs read and made."""
    made = {}
    for b in done:
        for p, t in b["outputs"].items():
            if t.startswith("code/") and homeless(p):
                made.setdefault(p, b)
    out = []
    for p, m in made.items():
        name = Path(p).name
        runs = [b for b in done if b["end"] > m["end"] and p not in b["outputs"] and (p in b["command"] or name in b["command"] and Path(p).parent in dirs(b))
                and re.search(re.escape(name) + r"(?![\w.])", re.sub(r"<<-?\s*'?(\w+)'?.*?\n\1\b", "", b["command"], flags=re.S))]
        if not runs:
            continue
        ins = [t for b in runs for q, t in b["inputs"].items() if q != p and not t.startswith("code/")]
        outs = [t for b in runs for q, t in b["outputs"].items() if not t.startswith("code/")]
        out.append({"path": p, "runs": runs, "distinct": len({b["command"] for b in runs}),
                    "input": max(set(ins), key=ins.count) if ins else "text", "returns": max(set(outs), key=outs.count) if outs else "text",
                    "last": runs[-1]["end"], "exists": Path(p).exists()})
    return sorted(out, key=lambda x: (-x["distinct"], -x["last"]))


def doc_line(p: Path) -> str:
    """The script's docstring or leading comment, first line, as its description."""
    try:
        lines = p.read_text(errors="replace").splitlines()[:25]
    except OSError:
        return ""
    for i, l in enumerate(lines):
        l = l.strip()
        if not l or l.startswith(("#!", "# -*-", "# ///", "# requires", "# dependencies", "# ]")) or l.startswith("set -"):
            continue
        if l.startswith(('"""', "'''")):
            t = l[3:].strip().rstrip("\"'").strip()
            return t or (lines[i + 1].strip() if i + 1 < len(lines) else "")
        return l.lstrip("#/ ").strip() if l.startswith(("#", "//")) else ""
    return ""


def keep(src, name, done):
    """Make a script a function: copied into kept/, wrapped by functions/NAME.sh with a header read from its runs."""
    home = Path(__file__).resolve().parent.parent
    src = Path(src).expanduser().resolve()
    if not src.is_file():
        sys.exit(f"no such script: {src}")
    fn = home / "functions" / f"{name}.sh"
    if fn.exists():
        sys.exit(f"already a function: {name}")
    seen = next((x for x in scripts(done) if x["path"] == str(src)), None)
    kept = home / "kept" / f"{name}{src.suffix}"
    kept.parent.mkdir(exist_ok=True)
    kept.write_bytes(src.read_bytes())
    run = {".py": 'uv run --no-project python', ".ts": "bun", ".sh": "bash"}.get(src.suffix, "")
    # the options its runs passed: the words after the script's name, up to the end of that command
    args = [re.split(r"[|;&>\n]", b["command"].split(src.name, 1)[-1], maxsplit=1)[0] for b in (seen["runs"] if seen else [])]
    flags = sorted({f for x in args for f in re.findall(r"(?:^|\s)(-{1,2}[a-zA-Z][\w-]*)", x)} - {"-h", "--help"})
    takes = lambda f, x: re.search(r"(?:^|\s)" + re.escape(f) + r"[\s=]+(?!-)\S", x)
    lines = [f"#!/usr/bin/env bash", f"# desc: {doc_line(src) or 'kept from ' + src.name}",
             f"# input: {seen['input'] if seen else 'file'}", f"# returns: {seen['returns'] if seen else 'text'}", "# group: mine"]
    for f in flags:
        lines.append(f"# opt:  {f} | {f.lstrip('-')} |" if any(takes(f, x) for x in args) else f"# flag: {f} | {f.lstrip('-')}")
    if seen:
        lines.append(f"# kept from {src} after {len(seen['runs'])} runs ({seen['distinct']} different)")
    lines += ['k="$(dirname "$0")/../kept/' + kept.name + '"',
              # a printed line that names a file is the function's output; the rest is its log
              f'{run} "$k" "$@" | while IFS= read -r l; do if [ -e "$l" ]; then echo "output: $l"; else echo "$l"; fi; done',
              'exit "${PIPESTATUS[0]}"']
    fn.write_text("\n".join(lines) + "\n")
    fn.chmod(0o755)
    ex = home / ".git" / "info" / "exclude"            # kept functions are personal: never pushed
    if ex.exists():
        have = ex.read_text().splitlines()
        with open(ex, "a") as f:
            for q in (f"/kept/", f"/functions/{name}.sh"):
                if q not in have:
                    f.write(q + "\n")
    print(fn.read_text(), end="")
    print(f"created {fn}: edit its header to fix the types or options; fk env links it")


def ago(t):
    s = time.time() - t
    return f"{s:.0f}s" if s < 60 else f"{s / 60:.0f}m" if s < 3600 else f"{s / 3600:.0f}h" if s < 86400 else f"{s / 86400:.0f}d"


def rel(p, base):
    home = str(Path.home())
    p = re.sub(r"^/private/tmp/claude-\d+/.*?/scratchpad/", "scratchpad/", p)     # a session's scratchpad, by its name
    return os.path.relpath(p, base) if p.startswith(base + os.sep) else "~" + p[len(home):] if p.startswith(home) else p


def place(cwd):
    """A block's folder by its name; the home folder as ~."""
    return "~" if Path(cwd) == Path.home() else Path(cwd).name


def one_line(cmd, w):
    c = " ".join(l.strip() for l in cmd.strip().splitlines() if l.strip() and not l.strip().startswith("#"))
    return c if len(c) <= w else c[:w - 1] + "…"


def since(a, d):
    v = a[a.index("--since") + 1] if "--since" in a else d
    m = re.fullmatch(r"(\d+)([smhd])", v) or sys.exit(f"--since takes a span like 30m, 2h, 7d (got {v})")
    return time.time() - int(m[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m[2]], v


def main(cmd="list", *a):
    a = list(a)
    if cmd.startswith("-"):
        cmd, a = "list", [cmd] + a
    done, pend = read_new()
    n = int(a[a.index("-n") + 1]) if "-n" in a else 20
    if cmd == "list":
        cut, span = since(a, "24h")
        shown = [r for r in done if r["end"] >= cut and ("--all" in a or r["outputs"] or r["status"])]
        now = running(pend)
        if "--json" in a:
            for r in shown[-n:] + now:
                print(json.dumps(r))
            return
        print(f"last {span}: {len(shown)} blocks that made or failed something" + (f", {len(now)} running" if now else "")
              + (f" (latest {n}; -n for more)" if len(shown) > n else ""))
        for r in shown[-n:]:
            st = "block" if not r["status"] else "failed"
            outs = list(r["outputs"])
            o = f"→ {rel(outs[0], r['cwd'])}" + (f" +{len(outs) - 1}" if len(outs) > 1 else "") if outs else ""
            print(f"{st:<7} {r['id']}  {one_line(r['command'], 40):<40}  {r['session'][:4]} {place(r['cwd']):<12} {r['end'] - r['start']:>5.0f}s  {o}")
        for r in now:
            print(f"running {r['id']}  {one_line(r['command'], 40):<40}  {r['session'][:4]} {place(r['cwd']):<12} {ago(r['start']):>6}")
    elif cmd == "scripts":
        rows = scripts(done)
        print(f"{len(rows)} scripts written by blocks and run again, in no repository")
        for x in rows[:n]:
            gone = "" if x["exists"] else "  (gone)"
            print(f"{len(x['runs']):>4} runs {x['distinct']:>3} different  {x['input'] + ' -> ' + x['returns']:<22} {ago(x['last']):>4} ago  {rel(x['path'], str(Path.home()))}{gone}")
        print("fk keep SCRIPT NAME   makes one a function")
    elif cmd == "keep":
        if len(a) != 2:
            sys.exit("usage: fk keep SCRIPT NAME")
        keep(a[0], a[1], done)
    elif cmd == "why":
        target = str(Path(a[0]).expanduser().resolve()) if a else sys.exit("usage: fk why PATH")
        def show(p, pre, depth):
            b = next((r for r in reversed(done) if p in r["outputs"]), None)
            if b is None or depth > 6:
                return False
            print(f"{pre}{Path(p).name}  ←  block {b['id']} ({b['session'][:4]} {place(b['cwd'])}): {one_line(b['command'], 70)}")
            for q in b["inputs"]:
                if not show(q, pre + "   ", depth + 1):
                    print(f"{pre}   {Path(q).name}")
            return True
        if not show(target, "", 0):
            sys.exit(f"no recorded call or block made {a[0]}")
    elif cmd == "show":
        want = a[0] if a else sys.exit("usage: fk block ID")
        r = next((r for r in reversed(done + pend) if r["id"].endswith(want)), None) or sys.exit(f"no block {want}")
        print(f"block {r['id']}  {sig(r) if 'inputs' in r else 'running'}  session {r['session']} {r.get('agent', '')}  {rel(r['cwd'], '/')}")
        print(datetime.fromtimestamp(r["start"]).strftime("%Y-%m-%d %H:%M:%S"), f"{r.get('end', time.time()) - r['start']:.0f}s",
              "exit " + str(r.get("status", "?")), (r.get("what") or ""))
        print(r["command"])
        for k in ("inputs", "outputs"):
            for p, t in r.get(k, {}).items():
                print(f"  {k[:-1]:<6} {t:<10} {rel(p, r['cwd'])}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:])
