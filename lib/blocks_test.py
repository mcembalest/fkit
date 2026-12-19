#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Invariants of blocks (run by fk verify): a Bash block read from a transcript is typed by the files it read
and the files it wrote; a transcript is read once, from where the last read stopped; a script a block wrote and
later blocks ran is listed, and keep makes it a function whose header says what its runs read and made."""
import json, os, sys, tempfile, time
from pathlib import Path

TMP = Path(tempfile.mkdtemp()).resolve()
os.environ["FK_CALLS"] = str(TMP / "state/calls.jsonl")
os.environ["FK_TRANSCRIPTS"] = str(TMP / "projects")
sys.path.insert(0, str(Path(__file__).parent))
import blocks

T = TMP / "projects/p/s.jsonl"
T.parent.mkdir(parents=True)
n = 0


def block(cmd, run, cwd=TMP):
    """Append a Bash block to the transcript and do what it does (run), between its two timestamps."""
    global n
    n += 1
    def iso():
        t = time.time()
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t * 1000) % 1000:03d}Z"
    time.sleep(0.05)                             # an agent's next block starts a turn later, never in the same millisecond
    use = {"timestamp": iso(), "cwd": str(cwd), "sessionId": "sess1234",
           "message": {"content": [{"type": "tool_use", "name": "Bash", "id": f"toolu_{n:08d}", "input": {"command": cmd}}]}}
    time.sleep(1.1)
    run(); out = ""
    res = {"timestamp": iso(), "cwd": str(cwd), "toolUseResult": {"stdout": out},
           "message": {"content": [{"type": "tool_result", "tool_use_id": f"toolu_{n:08d}", "content": out}]}}
    with open(T, "a") as f:
        f.write(json.dumps(use) + "\n" + json.dumps(res) + "\n")
    return f"{n:08d}"


def test_typed_blocks_and_scripts():
    (TMP / "in.csv").write_text("a\n1\n")
    s = TMP / "plot.py"
    block(f"cat > {s} <<'EOF'\n\"\"\"Plot a table.\"\"\"\nEOF", lambda: s.write_text('"""Plot a table."""\n'))
    for i in range(2):
        png = TMP / f"out{i}.png"
        block(f"uv run python {s} in.csv -o out{i}.png --dpi 90", lambda: png.write_bytes(b"x"))
    done, _ = blocks.read_new()
    assert len(done) == 3, done
    b = done[1]
    assert b["inputs"].get(str(TMP / "in.csv")) == "csv", b
    assert b["outputs"] == {str(TMP / "out0.png"): "image"}, b["outputs"]
    assert blocks.sig(b) == "code/py|csv -> image", blocks.sig(b)
    assert done[0]["outputs"] == {str(s): "code/py"}, done[0]

    again, _ = blocks.read_new()                # nothing new: nothing read twice
    assert len(again) == 3, len(again)

    [x] = [x for x in blocks.scripts(done) if x["path"] == str(s)]
    assert len(x["runs"]) == 2 and x["input"] == "csv" and x["returns"] == "image", x

    home = Path(blocks.__file__).resolve().parent.parent
    fn, kept = home / "functions/zz-test-plot.sh", home / "kept/zz-test-plot.py"
    try:
        blocks.keep(str(s), "zz-test-plot", done)
        h = fn.read_text()
        assert "# desc: Plot a table." in h and "# input: csv" in h and "# returns: image" in h, h
        assert "# opt:  -o | o |" in h and "# opt:  --dpi | dpi |" in h, h
    finally:
        fn.unlink(missing_ok=True); kept.unlink(missing_ok=True)
        if kept.parent.exists() and not any(kept.parent.iterdir()):
            kept.parent.rmdir()
        ex = home / ".git/info/exclude"
        if ex.exists():
            ex.write_text("".join(l for l in ex.read_text().splitlines(True) if "zz-test-plot" not in l))



def test_programs_and_cd_folders_are_not_inputs():
    sub, py = TMP / "sub", TMP / "bin/python3.11"
    sub.mkdir(); py.parent.mkdir(); py.write_text(""); py.chmod(0o755)
    (sub / "t.csv").write_text("a\n1\n")
    block(f"cd {sub} && {py} -c 'x' t.csv > t2.csv", lambda: (sub / "t2.csv").write_text("a\n"))
    done, _ = blocks.read_new()
    assert blocks.sig(done[-1]) == "csv -> csv", done[-1]


if __name__ == "__main__":
    test_typed_blocks_and_scripts()
    test_programs_and_cd_folders_are_not_inputs()
    print("blocks: ok")
