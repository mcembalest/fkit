#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""FKit's map: a command applied to every file of a folder, in parallel, one row per file. Standard library only.

The command runs once per file: {} in it is the file's path; with no {}, the file arrives on stdin. Its stdout is
the row: a JSON object becomes columns, anything else goes in `out`. A file that fails (non-zero exit, or a timeout)
is a row with status error, its exit code and the end of its stderr; the other files go on.

Each row is cached under $FK_CACHE/map by its key: the file's content and the command, where a file the command
names (a script, a config) counts by its content, as does each file or folder given with -d (code the script
imports). A rerun reads every unchanged file's row from the cache and runs
only new or changed ones. Failures are not cached.
"""
import csv, hashlib, json, os, shlex, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cli
from cli import CACHE, die, log, num, atomic, out_path

STORE = CACHE / "map"


def sha(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode()); h.update(b"\0")
    return h.hexdigest()


def file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def command_sha(cmd: str, depends: str = "") -> str:
    """The command and the content of every existing file it names, and of each file or folder in `depends` (code
    the command imports), so editing any of them changes every key."""
    named = [w for w in shlex.split(cmd) if w != "{}"] + [d.strip() for d in depends.split(",") if d.strip()]
    parts = []
    for w in named:
        p = Path(w).expanduser()
        files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file() and not any(
            q.startswith(".") or q == "__pycache__" for q in x.relative_to(p).parts)) if p.is_dir() else []
        parts += [f"{f.resolve()}={file_sha(f)}" for f in files]
    return sha(cmd, *sorted(parts))


def one(path: Path, cmd: str, csha: str, timeout):
    key = sha(file_sha(path), csha)[:16]
    hit = STORE / key[:2] / f"{key}.json"
    if hit.exists():
        return {**json.loads(hit.read_text()), "file": str(path), "key": key, "cached": True}
    argv = shlex.split(cmd)
    stdin = None
    if "{}" in argv:
        argv = [str(path) if a == "{}" else a for a in argv]
    else:
        stdin = open(path, "rb")
    t0 = time.time()
    try:
        p = subprocess.run(argv, stdin=stdin, capture_output=True, text=True, timeout=timeout)
        code, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        code, out, err = None, "", f"timed out after {timeout:g} s"
    except OSError as e:
        code, out, err = None, "", str(e)
    finally:
        if stdin:
            stdin.close()
    row = {"status": "ok" if code == 0 else "error", "exit": code, "seconds": round(time.time() - t0, 3)}
    if code == 0:
        try:
            v = json.loads(out)
            row.update(v if isinstance(v, dict) else {"out": out})
        except ValueError:
            row["out"] = out.rstrip("\n")
        hit.parent.mkdir(parents=True, exist_ok=True)
        atomic(hit, lambda t: Path(t).write_text(json.dumps(row)))
    else:
        row["error"] = err.strip()[-500:]
    return {**row, "file": str(path), "key": key, "cached": False}


def map(inp, opts):  # noqa: A001 - named after the function
    """A command over every file of a folder, cached per file by content and command; a CSV, one row per file."""
    folder = Path(inp)
    if not folder.is_dir():
        die(f"no such folder: {inp}")
    cmd = opts.get("-c") or die("give the command with -c (e.g. -c 'python measure.py {}')")
    files = sorted(p for p in folder.glob(opts.get("-g") or "*") if p.is_file() and not p.name.startswith("."))
    if not files:
        die(f"no files match {opts.get('-g') or '*'} in {folder}")
    csha, timeout = command_sha(cmd, opts.get("-d") or ""), num(opts, "-t")
    t0 = time.time()
    with ThreadPoolExecutor(num(opts, "-j", int) or os.cpu_count()) as ex:
        rows = list(ex.map(lambda p: one(p, cmd, csha, timeout), files))
    head = ["file", "status", "cached"]
    tail = ["exit", "seconds", "error", "key"]
    cols = head + [c for c in dict.fromkeys(k for r in rows for k in r) if c not in head + tail] + tail
    o = out_path(str(folder / folder.name), opts, ".map.csv", folder=folder.parent)

    def write(t):
        with open(t, "w", newline="") as f:
            w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader()
            for r in rows:
                w.writerow({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in r.items()})
    atomic(o, write)
    bad = [r for r in rows if r["status"] != "ok"]
    ran = sum(not r["cached"] for r in rows)
    log(f"{len(rows):,} file{'s' * (len(rows) != 1)}: {len(rows) - ran:,} from cache, {ran:,} run, {len(bad):,} failed ({time.time() - t0:.1f} s)")
    for r in bad[:5]:
        last = (r.get("error") or "").splitlines()
        log(f"  {Path(r['file']).name}: exit {r['exit']}: {last[-1] if last else ''}")
    return o


def run(script, argv):
    return cli.run(script, argv, globals())


if __name__ == "__main__":
    cli.main(globals())
