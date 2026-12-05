"""FKit's command line for Python functions: a function's header comments are its CLI.

Called through a module's main(): `python lib/<module>.py <function-script> args...`. The function
named after the function (dashes as underscores) takes (input, opts) and returns its result: a path,
printed as `output: <path>`, or for functions that return `text`, data printed on stdout.
Standard library only, so every module can use it whatever its own dependencies.
"""
import os, re, sys
from pathlib import Path

DATA = Path(os.environ.get("FK_DATA", Path.home() / "fkit-data"))
CACHE = Path(os.environ.get("FK_CACHE", Path.home() / ".cache" / "fkit"))


# ---- the header is the CLI ---------------------------------------------------------------
def spec(script: Path):
    s = {"name": script.stem, "input": "file", "returns": "", "opts": {}, "flags": {}, "desc": ""}
    for line in script.read_text().splitlines():
        if not line.startswith("#"):
            if line.strip():
                break
            continue
        m = re.match(r"^#\s*(desc|input|returns|opt|flag|dir|file):\s*(.*)$", line)
        if not m:
            continue
        kind, rest = m[1], m[2].strip()
        p = [x.strip() for x in rest.split("|")]
        if kind == "desc":
            s["desc"] = (s["desc"] + " " + rest).strip()
        elif kind in ("input", "returns"):
            s[kind] = rest
        elif kind == "flag":
            s["flags"][p[0]] = p[1] if len(p) > 1 else p[0]
        else:
            choices = [c.strip() for c in p[3].split(",")] if len(p) > 3 and p[3] else []
            s["opts"][p[0]] = {"label": p[1] if len(p) > 1 else p[0],
                              "default": p[2] if len(p) > 2 else "", "choices": choices}
    return s


def usage(s, code=1):
    o = " ".join(f"[{f} {v['label'].split(' (')[0].lower().replace(' ', '-')}]" for f, v in s["opts"].items())
    f = " ".join(f"[{x}]" for x in s["flags"])
    print(f"usage: {s['name']} {o} {f} {s['input']}".replace("  ", " "), file=sys.stderr)
    for k, v in s["opts"].items():
        extra = f" ({'|'.join(v['choices'])})" if v["choices"] else ""
        print(f"  {k}  {v['label']}{extra}" + (f"  [default {v['default']}]" if v["default"] else ""), file=sys.stderr)
    for k, v in s["flags"].items():
        print(f"  {k}  {v}", file=sys.stderr)
    sys.exit(code)


def parse(s, argv):
    opts = {k: v["default"] for k, v in s["opts"].items()}
    opts.update({k: False for k in s["flags"]})
    pos, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            usage(s, 0)
        if a in s["opts"]:
            if i + 1 >= len(argv):
                die(f"{a} needs a value")
            v, ch = argv[i + 1], s["opts"][a]["choices"]
            if ch and v not in ch:
                die(f"{a} must be one of {', '.join(ch)} (got {v})")
            opts[a], i = v, i + 2
        elif a in s["flags"]:
            opts[a], i = True, i + 1
        elif a.startswith("-") and len(a) > 1:
            die(f"unknown option {a}")
        else:
            pos.append(a); i += 1
    if len(pos) != 1:
        usage(s)
    return pos[0], opts


# ---- small helpers -----------------------------------------------------------------------
def die(msg):
    print(f"error: {msg}", file=sys.stderr); sys.exit(1)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def num(opts, k, cast=float):
    v = opts.get(k, "")
    if v in ("", None):
        return None
    try:
        return cast(v)
    except ValueError:
        die(f"{k} must be a number (got {v})")


def out_path(inp, opts, suffix, folder=None):
    """Default output beside the input (or in `folder`); -o overrides. Never the input itself."""
    o = Path(opts["-o"]).expanduser() if opts.get("-o") else (folder or Path(inp).parent) / (Path(inp).stem + suffix)
    if Path(inp).exists() and o.resolve() == Path(inp).resolve():
        die(f"refusing to overwrite the input: {o}")
    o.parent.mkdir(parents=True, exist_ok=True)
    return o


def atomic(path: Path, write):
    """write(tmp_path) then rename: readers never see a half-written file."""
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}{path.suffix}")
    try:
        write(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def need_file(p, what="file"):
    if not Path(p).is_file():
        die(f"no such {what}: {p}")


def run(script, argv, funcs):
    """Run the Python function behind a function script (looked up in `funcs`); returns (spec, result)."""
    s = spec(Path(script))
    inp, opts = parse(s, argv)
    fn = funcs.get(s["name"].replace("-", "_"))
    if not callable(fn):
        die(f"no python function for function {s['name']}")
    return s, fn(inp, opts)


def main(funcs):
    if len(sys.argv) < 2:
        die("usage: <module>.py <function-script> args...")
    s, res = run(sys.argv[1], sys.argv[2:], funcs)
    print(res if s["returns"].split("/")[0] == "text" else f"output: {res}")
