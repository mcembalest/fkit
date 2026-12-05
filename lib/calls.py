#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Every call fk runs, recorded; and the calls behind any file.

  calls.py record FN_FILE STATUS START INPUT INPUT_TYPE RETURNS OUTPUTS_FILE [OPTION...]   (fk, after each call)
  calls.py why PATH          (fk why PATH)
  calls.py page              (fk log) write the run log page, log.html beside FK_CALLS

A record is one JSON line in FK_CALLS (default ~/.local/state/fkit/calls.jsonl): the function,
its options, its input and the input's content hash, its outputs and theirs. A file is matched
to the call that made it by content, so moving or renaming it keeps its history. A folder
typed folder/X (leaderboard's folder/metrics) descends from the earlier calls that wrote an X
into it.
"""
import csv, hashlib, html, json, os, sys, time
from pathlib import Path

CALLS = Path(os.environ.get("FK_CALLS", Path.home() / ".local/state/fkit/calls.jsonl"))
HASHES = CALLS.with_name("hashes.json")      # (path, size, mtime) -> content hash, so nothing is hashed twice


def load_hashes():
    try:
        return json.loads(HASHES.read_text())
    except (OSError, ValueError):
        return {}


def file_hash(p: Path, memo):
    st = p.stat()
    k = f"{p}|{st.st_size}|{st.st_mtime_ns}"
    if k not in memo:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        memo[k] = h.hexdigest()
    return memo[k]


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


def cost(outs):
    """Model spend a call left in an output's .json sidecar (decide, ask), in dollars."""
    usd = 0.0
    for o in outs:
        try:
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
    agent = os.environ.get("AI_AGENT", "").split("_")[0] or ("claude-code" if os.environ.get("CLAUDECODE") else "")
    rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "fn": fn.stem, "fn_hash": file_hash(fn, memo)[:16],
           "status": int(status), "seconds": round(time.time() - float(start), 1), "cwd": os.getcwd(),
           "caller": agent or "you", "session": os.environ.get("CLAUDE_CODE_SESSION_ID", "")[:8], "usd": cost(outs),
           "opts": list(opts), "input_type": input_type, "returns": returns,
           "input": str(src) if is_path else inp, "input_is_path": is_path,
           # a folder input is matched by the calls that wrote into it, not hashed whole (it may be all of FK_DATA)
           "input_hash": content_hash(src, memo) if is_path and src.is_file() else None,
           "outputs": [{"path": str(o), "hash": content_hash(o, memo)} for o in outs]}
    CALLS.parent.mkdir(parents=True, exist_ok=True)
    with open(CALLS, "a") as f:
        f.write(json.dumps(rec) + "\n")
    HASHES.write_text(json.dumps(memo))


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
    HASHES.write_text(json.dumps(memo))


# ---- the run log page -----------------------------------------------------------------------
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
VIDEOS = {".mp4", ".mov", ".m4v", ".webm"}
e = html.escape


def size(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def view(p: Path):
    """What came out, small enough to take in at a glance."""
    if not p.exists():
        return '<p class="dim">gone</p>'
    ext = p.suffix.lower()
    if p.is_dir():
        files = sorted(x for x in p.iterdir() if not x.name.startswith("."))
        imgs = [x for x in files if x.suffix.lower() in IMAGES][:8]
        thumbs = "".join(f'<a href="{x.as_uri()}"><img class="t" src="{x.as_uri()}" loading="lazy"></a>' for x in imgs)
        names = "" if imgs else '<p class="dim">' + e(", ".join(x.name for x in files[:6])) + (" …" if len(files) > 6 else "") + "</p>"
        return f'<p class="dim">{len(files)} files</p>{thumbs}{names}'
    if ext in IMAGES:
        return f'<a href="{p.as_uri()}"><img src="{p.as_uri()}" loading="lazy"></a>'
    if ext in VIDEOS:
        return f'<video src="{p.as_uri()}" controls preload="metadata"></video>'
    if ext in (".csv", ".tsv"):
        try:
            with open(p, newline="") as f:
                rows = list(csv.reader(f, delimiter="\t" if ext == ".tsv" else ","))
        except (OSError, UnicodeDecodeError, csv.Error):
            return f'<p class="dim">{size(p.stat().st_size)}</p>'
        head, body = (rows[0], rows[1:]) if rows else ([], [])
        if "answer" in head:                    # a decision's table: the rarest answers first, where the news is
            k = head.index("answer"); n = {}
            for r in body:
                n[r[k] if k < len(r) else ""] = n.get(r[k] if k < len(r) else "", 0) + 1
            body = sorted(body, key=lambda r: n.get(r[k] if k < len(r) else "", 0))
        cell = lambda v: e(v if len(v) <= 60 else v[:57] + "…")
        t = "<tr>" + "".join(f"<th>{cell(h)}</th>" for h in head) + "</tr>"
        t += "".join("<tr>" + "".join(f"<td>{cell(v)}</td>" for v in r) + "</tr>" for r in body[:5])
        extra = ""
        try:
            counts = json.loads(p.with_suffix(".json").read_text()).get("counts")
            if counts:
                extra = " · " + " · ".join(f"{k} {v}" for k, v in counts.items())
        except (OSError, ValueError, AttributeError):
            pass
        return f'<p class="dim">{len(body)} rows{e(extra)}</p><table>{t}</table>'
    if ext == ".json":
        try:
            txt = p.read_text()[:600]
        except (OSError, UnicodeDecodeError):
            txt = ""
        return f"<pre>{e(txt)}</pre>"
    return f'<p class="dim">{size(p.stat().st_size)}</p>'


def page(limit=200):
    calls = load_calls()
    made = {}                                   # output path or hash -> the calls that made it, in order
    for i, c in enumerate(calls):
        for o in c["outputs"]:
            for k in {o["path"], o["hash"]} - {None}:
                made.setdefault(k, []).append(i)
    def maker(key, i):                          # the latest earlier call that made it
        return max((j for j in made.get(key, []) if j < i), default=None)
    out, day = [], None
    for i in range(len(calls) - 1, max(-1, len(calls) - 1 - limit), -1):
        c = calls[i]
        d, t = c["time"].split("T")
        if d != day:
            out.append(f"<h2>{d}</h2>"); day = d
        src = c["input"]
        j = maker(src, i)
        if j is None and c.get("input_hash"):
            j = maker(c["input_hash"], i)
        frm = f' <a class="dim" href="#c{j}">← {e(calls[j]["fn"])} {calls[j]["time"][11:16]}</a>' if j is not None else ""
        name = lambda s: e(Path(s).name or s) if c.get("input_is_path") or s.startswith("/") else e(s)
        outs = c["outputs"]
        meta = [f'{c["seconds"]} s'] if "seconds" in c else []
        if c.get("usd"):
            meta.append(f'${c["usd"]:.3f}')
        meta.append(e(c.get("caller", "")))
        bad = c.get("status", 0) != 0
        line = (f'<span class="t">{t[:5]}</span> <b>{e(c["fn"])}</b> <span class="dim">{e(" ".join(c["opts"]))}</span> '
                f'{name(src)}{frm} → ' + (", ".join(f'<a href="{Path(o["path"]).as_uri()}">{e(Path(o["path"]).name)}</a>' for o in outs)
                                          if outs else f'<span class="bad">failed ({c.get("status")})</span>')
                + f' <span class="dim r">{" · ".join(m for m in meta if m)}</span>')
        views = "".join(f'<div class="v">{view(Path(o["path"]))}</div>' for o in outs[:3])
        out.append(f'<section id="c{i}"{" class=fail" if bad else ""}><div class="l">{line}</div>{views}</section>')
    body = "\n".join(out) or '<p class="dim">No calls yet. Every fk function you or an agent runs shows up here.</p>'
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><title>fkit runs</title>
<style>
:root{{color-scheme:light dark;--dim:#777;--line:#8883}}
body{{font:14px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;max-width:1100px;margin:24px auto;padding:0 16px}}
h1{{font-size:15px;margin:0 0 4px}} h2{{font-size:13px;color:var(--dim);margin:28px 0 6px;font-weight:normal}}
section{{border-top:1px solid var(--line);padding:10px 0}} section:target{{background:#ff02}}
.l{{display:flex;gap:6px;flex-wrap:wrap;align-items:baseline}} .r{{margin-left:auto}}
.dim{{color:var(--dim)}} .bad{{color:#d33}} a{{color:inherit}} a.dim{{text-decoration:none}}
.v{{margin:8px 0 0 52px}} .v p{{margin:0 0 4px}}
.v img,.v video{{max-height:220px;max-width:100%;border:1px solid var(--line)}} .v img.t{{height:90px;margin:0 4px 4px 0}}
table{{border-collapse:collapse;font-size:12px}} td,th{{border:1px solid var(--line);padding:2px 6px;text-align:left}}
pre{{margin:0;font-size:12px;white-space:pre-wrap;max-height:160px;overflow:hidden}}
</style></head><body><h1>fkit runs</h1><p class="dim">{len(calls)} calls · newest first · updates while you watch</p>
{body}
<script>setInterval(()=>{{if(scrollY<40&&![...document.querySelectorAll('video')].some(v=>!v.paused))location.reload()}},5000)</script>
</body></html>"""
    dest = CALLS.with_name("log.html")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp"); tmp.write_text(doc); tmp.replace(dest)
    return dest


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:] or [""]
    if cmd == "record":
        record(*rest)
    elif cmd == "why" and len(rest) == 1:
        why(rest[0])
    elif cmd == "page":
        print(page())
    else:
        sys.exit(__doc__)
