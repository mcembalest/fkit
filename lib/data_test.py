#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy>=2", "pandas>=2", "scikit-learn>=1.5", "torch>=2.5", "matplotlib>=3.9"]
# ///
"""Invariants of the data tools (run by fk verify): splits never overlap, scaling and PCA learn
from the training split only, a seed fixes the result, samples have the sizes asked for;
shuffle-score grades orderings as documented.
Runs the tools' own functions with CLI arguments, on a small table made here (no downloads)."""
import atexit, json, shutil, sys, tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True                  # keep lib/ free of __pycache__
sys.path.insert(0, str(Path(__file__).parent))
import data

data.log = lambda *a: None
TOOLS = Path(__file__).parent.parent / "tools"
TMP = Path(tempfile.mkdtemp(prefix="fk-data-test-"))
atexit.register(shutil.rmtree, TMP, True)


def fk(tool, *args):
    return Path(data.run(TOOLS / f"{tool}.sh", [str(a) for a in args])[1])


def arrays(p):
    d = data.load_ds(p)
    return d["X_train"], d["y_train"], d["X_test"], d["y_test"]


def ids(X):                                   # column 0 is a unique row id
    return set(X[:, 0].astype(int).tolist())


rng = np.random.default_rng(1)
n = 200
csv = TMP / "t.csv"
csv.write_text("id,a,b,label\n" + "".join(
    f"{i},{rng.normal():.4f},{rng.normal():.4f},{i % 3}\n" for i in range(n)))
DS = fk("csv-to-ds", "-s", 3, csv)


def test_split_partitions_the_rows():
    Xtr, _, Xte, _ = arrays(DS)
    assert not ids(Xtr) & ids(Xte), "a row is in both train and test"
    assert ids(Xtr) | ids(Xte) == set(range(n)), "rows lost in the split"


def test_seed_fixes_the_result():
    a = fk("ds-sample", "-n", 30, "-t", 10, "-s", 5, "-o", TMP / "s1.npz", DS)
    b = fk("ds-sample", "-n", 30, "-t", 10, "-s", 5, "-o", TMP / "s2.npz", DS)
    c = fk("ds-sample", "-n", 30, "-t", 10, "-s", 6, "-o", TMP / "s3.npz", DS)
    assert all(np.array_equal(x, y) for x, y in zip(arrays(a), arrays(b))), "same seed, different sample"
    assert not np.array_equal(arrays(a)[0], arrays(c)[0]), "different seeds, same sample"
    again = fk("csv-to-ds", "-s", 3, "-o", TMP / "again.npz", csv)
    assert all(np.array_equal(x, y) for x, y in zip(arrays(DS), arrays(again))), "same seed, different split"


def test_sample_sizes_and_membership():
    Xtr, _, Xte, _ = arrays(DS)
    for nt, tt, want in [(30, 10, (30, 10)), (0, 5, (len(Xtr), 5)), (10**6, 0, (len(Xtr), len(Xte)))]:
        s = fk("ds-sample", "-n", nt, "-t", tt, "-o", TMP / "s.npz", DS)
        a, ya, b, yb = arrays(s)
        assert (len(a), len(b)) == want == (len(ya), len(yb)), f"-n {nt} -t {tt}: got {len(a)}, {len(b)}"
        assert ids(a) <= ids(Xtr) and ids(b) <= ids(Xte), "sample crossed splits"


def test_scale_and_pca_learn_from_train_only():
    Xtr, ytr, Xte, yte = arrays(DS)
    other = data.save_ds(TMP / "other.npz", Xtr, ytr, Xte * 100 + 7, yte, data.load_ds(DS)["meta"])
    for tool, args in [("ds-scale", ["-m", "standard"]), ("ds-scale", ["-m", "minmax"]), ("ds-pca", ["-k", 2])]:
        a = arrays(fk(tool, *args, "-o", TMP / "a.npz", DS))[0]
        b = arrays(fk(tool, *args, "-o", TMP / "b.npz", other))[0]
        assert np.allclose(a, b), f"{tool} {args}: changing the test split changed the training split"


def test_evaluate_and_predict_agree():
    m = fk("train", "-a", "linear", DS)
    r = json.loads(fk("evaluate", m).read_text())
    p = pd.read_csv(fk("predict", m))
    assert r["n_test"] == len(p) == len(arrays(DS)[3])
    assert abs(r["accuracy"] - (p.y_true == p.y_pred).mean()) < 1e-3


def test_shuffle_score():
    truth = [3, 0, 4, 1, 2]                       # file i holds original chunk truth[i]
    run = TMP / "run.json"; run.write_text(json.dumps({"permutation": truth}))
    def score(sub):
        (TMP / "sub.json").write_text(json.dumps(sub))
        return json.loads(data.run(TOOLS / "shuffle-score.sh", ["-p", str(TMP / "sub.json"), str(run)])[1])
    assert score(truth) == {"n": 5, "exact": 1.0, "adjacent": 1.0, "kendall_tau": 1.0}
    assert score([4 - t for t in truth])["kendall_tau"] == -1.0
    shifted = score({"submission": [(t + 1) % 5 for t in truth]})   # right order, wrong start
    assert shifted["exact"] == 0 and shifted["adjacent"] == 0.75, shifted


if __name__ == "__main__":
    failed = 0
    for name, f in [(k, v) for k, v in globals().items() if k.startswith("test_")]:
        try:
            f(); print(f"pass  {name}")
        except AssertionError as e:
            failed += 1; print(f"FAIL  {name}: {e}")
    sys.exit(1 if failed else 0)
