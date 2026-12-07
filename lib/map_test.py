#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Invariants of map (run by fk verify): one row per file, a JSON line becomes columns and plain text an `out`
column, a failing file is a row and the rest go on, a rerun computes only files whose content or command changed,
and each row's key is its file's content plus the command (a script it names counts by its content)."""
import csv, os, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.environ["FK_CACHE"] = tempfile.mkdtemp()
import mapper as fkmap

FUNCTIONS = Path(__file__).parent.parent / "functions"
TMP = Path(tempfile.mkdtemp())


def run(*args):
    out = Path(fkmap.run(FUNCTIONS / "map.sh", [str(a) for a in args])[1])
    return list(csv.DictReader(open(out)))


def test_rows_failures_and_cache():
    d = TMP / "in"; d.mkdir()
    for i in range(4):
        (d / f"{i}.txt").write_text("x" * i)
    (d / "skip.md").write_text("not matched")
    script = TMP / "size.sh"           # prints a JSON row; fails on the empty file
    script.write_text('n=$(wc -c < "$1" | tr -d " "); [ "$n" -gt 0 ] || { echo empty >&2; exit 3; }; echo "{\\"n\\": $n}"\n')
    cmd = f"bash {script} {{}}"
    rows = run("-c", cmd, "-g", "*.txt", "-o", TMP / "a.csv", d)
    by = {Path(r["file"]).name: r for r in rows}
    assert sorted(by) == ["0.txt", "1.txt", "2.txt", "3.txt"], by
    assert by["2.txt"]["n"] == "2" and by["2.txt"]["status"] == "ok" and by["2.txt"]["cached"] == "False", by
    assert by["0.txt"]["status"] == "error" and "empty" in by["0.txt"]["error"] and by["0.txt"]["exit"] == "3", by["0.txt"]
    assert len({r["key"] for r in rows}) == 4, "each file has its own key"

    (d / "3.txt").write_text("changed")      # one file changes: only it runs again
    again = {Path(r["file"]).name: r for r in run("-c", cmd, "-g", "*.txt", "-o", TMP / "b.csv", d)}
    assert again["3.txt"]["cached"] == "False" and again["3.txt"]["n"] == "7", again["3.txt"]
    assert again["1.txt"]["cached"] == "True" and again["1.txt"]["key"] == by["1.txt"]["key"], again["1.txt"]
    assert again["0.txt"]["cached"] == "False", "a failure is not cached: it runs again"

    script.write_text(script.read_text() + "# edited\n")   # the script changes: every key changes
    edited = {Path(r["file"]).name: r for r in run("-c", cmd, "-g", "*.txt", "-o", TMP / "c.csv", d)}
    assert all(r["cached"] == "False" for r in edited.values()) and edited["1.txt"]["key"] != by["1.txt"]["key"], edited

    lib = TMP / "lib"; lib.mkdir(); (lib / "helper.sh").write_text("# v1\n")   # code the script uses, named with -d
    first = run("-c", cmd, "-g", "1.txt", "-d", lib, "-o", TMP / "d.csv", d)
    (lib / "helper.sh").write_text("# v2\n")
    after = run("-c", cmd, "-g", "1.txt", "-d", lib, "-o", TMP / "e.csv", d)
    assert after[0]["cached"] == "False" and after[0]["key"] != first[0]["key"], "a -d change reruns every file"


def test_plain_text_output():
    d = TMP / "words"; d.mkdir()
    (d / "a.txt").write_text("hello world\n")
    rows = run("-c", "wc -w", d)
    assert rows[0]["out"].strip() == "2" and rows[0]["status"] == "ok", rows


if __name__ == "__main__":
    failed = 0
    for name, f in [(k, v) for k, v in globals().items() if k.startswith("test_")]:
        try:
            f(); print(f"pass  {name}")
        except AssertionError as e:
            failed += 1; print(f"FAIL  {name}: {e}")
    sys.exit(1 if failed else 0)
