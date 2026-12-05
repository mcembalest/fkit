#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""FKit's machine functions: what this Mac spent and what it is running. Standard library only.

Each returns a CSV in $FK_DATA/machine (or -o) and logs a readable table on stderr.
"""
import csv, json, os, re, subprocess, sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cli
from cli import DATA, die, log, num, atomic


def since(window):
    """Start of a window: '24h', '7d', '90m' back from now, or 'today' (local midnight)."""
    now = datetime.now().astimezone()
    if window == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", window)
    if not m:
        die(f"window must look like 90m, 24h, 7d or today (got {window})")
    return now - timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[m[2]]: float(m[1])})


def secs(t):
    """ps time '[[dd-]hh:]mm:ss[.cc]' -> seconds."""
    d, _, t = t.rpartition("-")
    s = 0.0
    for x in t.split(":"):
        s = s * 60 + float(x)
    return s + int(d or 0) * 86400


def save_csv(name, opts, rows, cols):
    o = Path(opts["-o"]).expanduser() if opts.get("-o") else DATA / "machine" / f"{name}.csv"
    o.parent.mkdir(parents=True, exist_ok=True)
    def w(t):
        with open(t, "w", newline="") as f:
            csv.writer(f).writerows([cols, *rows])
    return atomic(o, w)


def table(rows, cols, empty):
    """Right-aligned text table for the log."""
    if not rows:
        return empty
    cells = [list(map(str, cols))] + [[str(v) for v in r] for r in rows]
    w = [max(len(r[i]) for r in cells) for i in range(len(cols))]
    return "\n".join("  ".join(c.rjust(w[i]) for i, c in enumerate(r)) for r in cells)


# $ per million tokens: input, output, cache read. Cache writes are 1.25x input (5 min), 2x (1 h);
# fast mode is 2x. First matching prefix wins. Source: Anthropic list prices, 2026-11.
PRICES = [("claude-fable-5-2", 8, 40, .20), ("claude-mythos-5-2", 8, 40, .20),
          ("claude-fable-5-1", 10, 50, .25), ("claude-mythos-5-1", 10, 50, .25),
          ("claude-fable-5", 10, 50, 1), ("claude-mythos-5", 10, 50, 1),
          ("claude-opus-5-5", 4, 20, .20), ("claude-opus-5", 5, 25, .50), ("claude-opus-4", 5, 25, .50),
          ("claude-sonnet-5-5", 2, 10, .10), ("claude-sonnet-5", 2, 10, .20), ("claude-sonnet-4", 3, 15, .30),
          ("claude-haiku-5-5", .10, .50, .01), ("claude-haiku-4", 1, 5, .10)]


def call_cost(model, u):
    p = next((p for p in PRICES if model.startswith(p[0])), None)
    if p is None:
        return None
    cc = u.get("cache_creation") or {}
    w5 = cc.get("ephemeral_5m_input_tokens", u.get("cache_creation_input_tokens", 0) if not cc else 0)
    w1 = cc.get("ephemeral_1h_input_tokens", 0)
    inp, read, out = u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0), u.get("output_tokens", 0)
    k = (2 if u.get("speed") == "fast" else 1) * (5 if p[0] == "claude-haiku-5-5" and inp + read + w5 + w1 > 100_000 else 1)
    return k * (inp * p[1] + w5 * p[1] * 1.25 + w1 * p[1] * 2 + read * p[3] + out * p[2]) / 1e6


def ai_spend(inp, opts):
    start, by = since(inp), opts["-b"]
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"
    seen, agg, unpriced, home = set(), {}, set(), str(Path.home())
    for f in root.rglob("*.jsonl"):
        if f.stat().st_mtime < start.timestamp():
            continue
        for line in f.open(errors="replace"):
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") or {}
            u, mid = m.get("usage"), m.get("id")
            if d.get("type") != "assistant" or not u or mid in seen or "timestamp" not in d:
                continue
            t = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).astimezone()
            if t < start:
                continue
            seen.add(mid)
            model = m.get("model", "")
            c = call_cost(model, u)
            if c is None:
                if model != "<synthetic>":
                    unpriced.add(model)
                continue
            key = {"project": (d.get("cwd") or "?").replace(home, "~", 1), "model": model,
                   "day": t.strftime("%Y-%m-%d"), "hour": t.strftime("%Y-%m-%d %H:00"), "session": d.get("sessionId", "?")}[by]
            a = agg.setdefault(key, {"usd": 0.0, "in": 0, "out": 0, "calls": 0, "sessions": set()})
            a["usd"] += c; a["calls"] += 1; a["sessions"].add(d.get("sessionId"))
            a["in"] += sum(u.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            a["out"] += u.get("output_tokens", 0)
    rows = sorted(([k, round(a["usd"], 2), round(a["in"] / 1e6, 2), round(a["out"] / 1e6, 3), a["calls"], len(a["sessions"])]
                   for k, a in agg.items()), key=lambda r: (r[0] if by in ("day", "hour") else -r[1]))
    cols = [by, "usd", "input_mtok", "output_mtok", "calls", "sessions"]
    o = save_csv(f"ai-spend_{inp}_{by}", opts, rows, cols)
    log(table(rows[:25], cols, "no Claude Code calls in this window"))
    log(f"total ${sum(r[1] for r in rows):,.2f} over {sum(r[4] for r in rows)} calls since {start:%Y-%m-%d %H:%M} (API list prices)")
    if unpriced:
        log(f"not priced (unknown model): {', '.join(sorted(unpriced))}")
    return o


def readings(log_text, start):
    """(time, charge, source) from `pmset -g log` text, from start on, dropping repeats."""
    pts = []
    for m in re.finditer(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4}) .*?Using (Batt|AC|BATT)[ \t]*\(Charge:[ \t]*(\d+)", log_text, re.M):
        t = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S %z")
        p = (t, int(m[3]), "battery" if m[2].lower() == "batt" else "ac")
        if t >= start and (not pts or pts[-1][1:] != p[1:]):
            pts.append(p)
    return pts


SAMPLES = DATA / "machine" / "power_samples.csv"


def proc_name(comm, vm):
    """Readable name for a process path; the macOS VM process gets the tool that started it."""
    if re.search(r"Virtualization\.VirtualMachine", comm):
        return f"VM ({vm})" if vm else "VM"
    return Path(comm).name


def sample_power():
    """One reading of `top`'s energy impact per process, added to SAMPLES, which keeps 7 days (top's first reading is all zeros: take the second)."""
    out = subprocess.run(["top", "-l", "2", "-s", "1", "-n", "40", "-o", "power", "-stats", "pid,power"],
                         capture_output=True, text=True).stdout
    last = out[out.rfind("PID"):]
    comms = dict(l.split(None, 1) for l in subprocess.run(["ps", "-Ao", "pid=,comm="], capture_output=True, text=True).stdout.split("\n") if l.strip())
    vm = "colima" if any("colima" in c for c in comms.values()) else ""
    agg = {}
    for pid, p in re.findall(r"^(\d+)\s+([\d.]+)", last, re.M):
        if pid in comms and float(p) >= 1:
            n = proc_name(comms[pid].strip(), vm)
            agg[n] = agg.get(n, 0) + float(p)
    now = datetime.now().astimezone()
    t = now.strftime("%Y-%m-%d %H:%M:%S %z")
    keep = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    old = [r for r in csv.reader(open(SAMPLES))][1:] if SAMPLES.exists() else []
    rows = [r for r in old if r[0] >= keep] + ([[t, n, round(p, 1)] for n, p in agg.items()] or [[t, "", 0]])
    def w(f):
        with open(f, "w", newline="") as h:
            csv.writer(h).writerows([["time", "name", "power"], *rows])
    SAMPLES.parent.mkdir(parents=True, exist_ok=True)
    atomic(SAMPLES, w)


def power_between(a, b):
    """{name: mean energy impact} over the samples taken from a to b, and how many samples."""
    if not SAMPLES.exists():
        return {}, 0
    times, tot = set(), {}
    for r in csv.DictReader(open(SAMPLES)):
        t = datetime.strptime(r["time"], "%Y-%m-%d %H:%M:%S %z")
        if a <= t <= b:
            times.add(t)
            if r["name"]:
                tot[r["name"]] = tot.get(r["name"], 0) + float(r["power"])
    return {n: p / len(times) for n, p in tot.items()}, len(times)


def power_log(inp, opts):
    start = since(inp)
    sample_power()
    avg, n = power_between(start, datetime.now().astimezone())
    total = sum(avg.values()) or 1
    rows = sorted(([k, round(v, 1), round(100 * v / total, 1)] for k, v in avg.items()), key=lambda r: -r[1])
    cols = ["name", "avg_power", "share_pct"]
    o = save_csv(f"power_{inp}", opts, rows, cols)
    log(table(rows[:15], cols, "no samples yet"))
    log(f"{n} samples since {start:%Y-%m-%d %H:%M} (energy impact from top; each run adds one, so run it on a timer)")
    return o


def battery_log(inp, opts):
    start = since(inp)
    pts = readings(subprocess.run(["pmset", "-g", "log"], capture_output=True, text=True).stdout, start)
    now = re.search(r"'(AC|Battery) Power'.*?(\d+)%", subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout, re.S)
    if now:                                    # the log only records changes: add the live reading
        p = (datetime.now().astimezone(), int(now[2]), "ac" if now[1] == "AC" else "battery")
        if not pts or pts[-1][1:] != p[1:]:
            pts.append(p)
    if not pts:
        die("no battery readings in this window (desktop Mac, or the power log was cleared)")
    rows = [[t.strftime("%Y-%m-%d %H:%M"), round((t - pts[0][0]).total_seconds() / 3600, 3), c, s] for t, c, s in pts]
    o = save_csv(f"battery_{inp}", opts, rows, ["time", "hours", "charge", "source"])
    # discharge: intervals that start on battery and don't gain charge (brief "battery" blips while charging don't count)
    iv = [(a, b) for a, b in zip(pts, pts[1:]) if a[2] == "battery" and b[1] <= a[1]]
    hrs = sum((b[0] - a[0]).total_seconds() for a, b in iv) / 3600
    lost = sum(a[1] - b[1] for a, b in iv)
    log(f"{len(pts)} readings since {start:%Y-%m-%d %H:%M}; now {pts[-1][1]}% on {pts[-1][2]}")
    if hrs:
        log(f"on battery {hrs:.1f} h, lost {lost}% ({lost / hrs:.1f}%/h, sleep included)")
        steep = sorted(((a[1] - b[1]) / max((b[0] - a[0]).total_seconds() / 3600, 1 / 3), a, b) for a, b in iv)[-3:]
        for r, a, b in reversed(steep):
            if r > 0:
                log(f"  steep: {a[0]:%m-%d %H:%M} -> {b[0]:%H:%M}  {a[1]}% -> {b[1]}%  ({r:.0f}%/h)")
                avg, n = power_between(a[0], b[0])
                if n:
                    top = sorted(avg.items(), key=lambda x: -x[1])[:4]
                    log(f"         most power ({n} samples): " + ", ".join(f"{k} {v:.0f}" for k, v in top))
    return o


def left_running(inp, opts):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", inp)
    if not m:
        die(f"age must look like 90m, 6h or 2d (got {inp})")
    age = float(m[1]) * {"m": 60, "h": 3600, "d": 86400}[m[2]]
    min_mb = num(opts, "-m") or 0
    # who keeps the Mac awake: pmset assertions, credited to the process they were created for
    awake = {}
    for blk in re.split(r"\n\s*(?=pid \d+\()", subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True).stdout):
        h = re.match(r"pid (\d+)\(([^)]+)\): \[\S+\] \S+ (\w+) named: \"([^\"]*)\"", blk)
        if not h or not h[3].startswith("Prevent") or h[2] in ("powerd", "WindowServer"):
            continue
        pid = int((re.search(r"Created for PID: (\d+)", blk) or h)[1])
        res = re.search(r"Resources: (.+)", blk)
        awake[pid] = res[1].strip() if res else h[4]
    rows, procs = [], {}
    ps = subprocess.run(["ps", "-Ao", "pid=,ppid=,etime=,time=,rss=,comm="], capture_output=True, text=True).stdout
    for line in ps.splitlines():
        f = line.split(None, 5)
        procs[int(f[0])] = (int(f[1]), f[5])
    vm = "colima" if any("colima" in c for _, c in procs.values()) else ""
    def starter(pid):
        """The first parent that isn't a shell: who ran this command."""
        for _ in range(10):
            pid = procs.get(pid, (0, ""))[0]
            name = Path(procs.get(pid, (0, ""))[1]).name.lstrip("-")
            if pid <= 1 or name not in ("zsh", "bash", "sh", "env", "timeout", "nohup"):
                return name if pid > 1 else ""
        return ""
    for line in ps.splitlines():
        pid, _, et, ct, rss, comm = line.split(None, 5)
        pid, up, cpu, mb = int(pid), secs(et), secs(ct), int(rss) / 1024
        system = comm.startswith(("/System/", "/usr/", "/sbin/", "/Library/Apple/")) and not re.search(r"Virtualiz|qemu", comm)
        busy = mb >= min_mb or cpu / max(up, 1) > .05
        if pid in awake and Path(comm).name == "caffeinate" and starter(pid):
            awake[pid] = f"caffeinate, started by {starter(pid)}"
        if pid in awake or (up >= age and busy and not system):
            rows.append([pid, proc_name(comm, vm), round(up / 3600, 1), round(mb), round(cpu / 3600, 2),
                         round(100 * cpu / max(up, 1), 1), awake.get(pid, ""), comm])
    rows.sort(key=lambda r: (not r[6], -r[3]))
    cols = ["pid", "name", "up_hours", "mem_mb", "cpu_hours", "avg_cpu_pct", "keeps_awake", "path"]
    o = save_csv(f"left-running_{inp}", opts, rows, cols)
    log(table([r[:-1] for r in rows], cols[:-1], "nothing big or long-running, and nothing keeping the Mac awake"))
    return o


if __name__ == "__main__":
    cli.main(globals())
