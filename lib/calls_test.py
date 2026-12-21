#!/usr/bin/env python3
"""Tests for lib/calls.py: SQLite WAL hash cache concurrency, import-scoped code_hash, and effect gating."""
import concurrent.futures, os, sqlite3, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import calls


def test_wal_concurrent_writes():
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "hashes.sqlite"
        files = []
        for i in range(8):
            f = Path(d) / f"f{i}.txt"
            f.write_text(f"payload-{i}\n" * 100)
            files.append(f)

        def worker(p: Path):
            c = calls.HashCache(db)
            try:
                sha = calls.file_hash(p, c)
                c.flush()
                return sha
            finally:
                c.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            shas = list(ex.map(worker, files))
        assert len(set(shas)) == 8
        conn = sqlite3.connect(str(db))
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        count = conn.execute("SELECT count(*) FROM hashes").fetchone()[0]
        conn.close()
        assert mode.lower() == "wal", f"expected wal, got {mode}"
        assert count == 8, f"expected 8 cached hashes, got {count}"


def test_scoped_code_hash():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "fk").write_text("#!/bin/sh\n")
        lib = root / "lib"
        fns = root / "functions"
        lib.mkdir(); fns.mkdir()
        (lib / "cli.py").write_text("X = 1\n")
        (lib / "judge.py").write_text("import cli\nY = cli.X\n")
        (lib / "unrelated.py").write_text("Z = 1\n")
        fn = fns / "decide.sh"
        fn.write_text("#!/usr/bin/env bash\n# input: file\n# returns: csv\nexec \"$(dirname \"$0\")/../lib/judge.py\" \"$@\"\n")

        deps = [p.name for p in calls._lib_deps(fn, root)]
        assert "decide.sh" in deps and "judge.py" in deps and "cli.py" in deps and "fk" in deps
        assert "unrelated.py" not in deps, f"unrelated module leaked into deps: {deps}"


def test_effect_header_gates_memoization():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        inp = root / "in.csv"
        inp.write_text("a,b\n1,2\n")
        pure_fn = root / "pure.sh"
        pure_fn.write_text("#!/usr/bin/env bash\n# input: csv\n# returns: csv\n# effect: pure\n")
        default_fn = root / "def.sh"
        default_fn.write_text("#!/usr/bin/env bash\n# input: csv\n# returns: csv\n")
        nondet_fn = root / "net.sh"
        nondet_fn.write_text("#!/usr/bin/env bash\n# input: csv\n# returns: csv\n# effect: network\n")
        mut_fn = root / "mut.sh"
        mut_fn.write_text("#!/usr/bin/env bash\n# input: csv\n# returns: csv\n# effect: mutates\n")
        memo = {}
        assert calls.call_key(pure_fn, str(inp), (), memo) is not None
        assert calls.call_key(default_fn, str(inp), (), memo) is not None
        assert calls.call_key(nondet_fn, str(inp), (), memo) is None
        assert calls.call_key(mut_fn, str(inp), (), memo) is None


if __name__ == "__main__":
    test_wal_concurrent_writes()
    print("pass  test_wal_concurrent_writes")
    test_scoped_code_hash()
    print("pass  test_scoped_code_hash")
    test_effect_header_gates_memoization()
    print("pass  test_effect_header_gates_memoization")
