#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy>=2", "pandas>=2", "pyarrow>=15", "scipy>=1.11", "scikit-learn>=1.5", "torch>=2.5", "matplotlib>=3.9"]
# ///
"""Invariants of the data functions (run by fk verify): splits never overlap, scaling and PCA learn
from the training split only, a seed fixes the result, samples have the sizes asked for;
score grades orderings as documented.
Runs the functions' own functions with CLI arguments, on a small table made here (no downloads)."""
import atexit, json, shutil, sys, tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True                  # keep lib/ free of __pycache__
sys.path.insert(0, str(Path(__file__).parent))
import data

data.log = lambda *a: None
FUNCTIONS = Path(__file__).parent.parent / "functions"
TMP = Path(tempfile.mkdtemp(prefix="fk-data-test-"))
atexit.register(shutil.rmtree, TMP, True)


def fk(fn, *args):
    return Path(data.run(FUNCTIONS / f"{fn}.sh", [str(a) for a in args])[1])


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


def test_train_scales_from_train_only():
    Xtr, ytr, Xte, yte = arrays(DS)
    other = data.save_ds(TMP / "other.npz", Xtr, ytr, Xte * 100 + 7, yte, data.load_ds(DS)["meta"])
    for algo in ("linear", "knn"):
        a = data.load_model(fk("train", "-a", algo, "-o", TMP / "a.model", DS))["scale"]
        b = data.load_model(fk("train", "-a", algo, "-o", TMP / "b.model", other))["scale"]
        assert all(np.allclose(x, y) for x, y in zip(a, b)), f"{algo}: changing the test split changed the scaling"


def test_evaluate_and_predict_agree():
    m = fk("train", "-a", "linear", DS)
    r = json.loads(fk("evaluate", m).read_text())
    p = pd.read_csv(fk("predict", m))
    assert r["n_test"] == len(p) == len(arrays(DS)[3])
    assert abs(r["accuracy"] - (p.y_true == p.y_pred).mean()) < 1e-3


def test_score():
    truth = [3, 0, 4, 1, 2]                       # file i holds original chunk truth[i]
    run = TMP / "run.json"; run.write_text(json.dumps({"permutation": truth}))
    def score(sub):
        (TMP / "sub.json").write_text(json.dumps(sub))
        return json.loads(data.run(FUNCTIONS / "score.sh", ["-p", str(TMP / "sub.json"), str(run)])[1])
    assert score(truth) == {"n": 5, "exact": 1.0, "adjacent": 1.0, "kendall_tau": 1.0}
    assert score([4 - t for t in truth])["kendall_tau"] == -1.0
    shifted = score({"submission": [(t + 1) % 5 for t in truth]})   # right order, wrong start
    assert shifted["exact"] == 0 and shifted["adjacent"] == 0.75, shifted


def test_text_features_learn_from_train_only():
    tr, te = TMP / "tx.csv", TMP / "tx_test.csv"
    words = ["card lost today", "card stolen now", "transfer late again", "transfer failed again"] * 10
    tr.write_text("text,label\n" + "".join(f"{w} n{i},{w.split()[0]}\n" for i, w in enumerate(words)))
    te.write_text("text,label\nzebra card lost,card\ntransfer zebra late,transfer\n")
    d = data.load_ds(fk("csv-to-ds", "-t", "label", "-T", te, tr))
    assert not any("zebra" in f for f in d["meta"]["features"]), "a test-only word became a feature"
    assert len(d["y_test"]) == 2 and d["meta"]["classes"] == ["card", "transfer"]


def test_tables_profile_rows_join():
    t = TMP / "q.csv"
    t.write_text("id,topic,p\n" + "".join(f"{i},{'ab'[i % 2]},{i / 10}\n" for i in range(10)))
    prof = json.loads(fk("profile", t).read_text())
    assert prof["rows"] == 10 and prof["columns"]["topic"]["values"] == {"a": 5, "b": 5}, prof
    flags = TMP / "flags.csv"  # True/False is a category, and a column with no values has no numbers
    flags.write_text("ok,empty\n" + "True,\n" * 3 + "False,\n")
    cols = json.loads(fk("profile", flags).read_text())["columns"]
    assert cols["ok"]["values"] == {"False": 1, "True": 3} and cols["empty"] == {"missing": 4, "distinct": 0, "kind": "number"}, cols
    got = pd.read_csv(fk("rows", "-w", "p > 0.5", "-s", "p", "-c", "id,p", t))
    assert got["id"].tolist() == [9, 8, 7, 6] and list(got.columns) == ["id", "p"]
    other = TMP / "o.csv"; other.write_text("id,score\n" + "".join(f"{9 - i},{i}\n" for i in range(10)))
    by_key = pd.read_csv(fk("join", "-w", other, "-k", "id", "-o", TMP / "j1.csv", t))
    assert (by_key["score"] == 9 - by_key["id"]).all(), "matched on the key"
    by_row = pd.read_csv(fk("join", "-w", other, "-c", "score", "-o", TMP / "j2.csv", t))
    assert by_row["score"].tolist() == list(range(10)), "row by row"


def test_group_aggregates_pivots_and_reads_parquet():
    t = TMP / "trials.csv"                 # 2 runs x 3 tasks x 2 attempts; run b passes everything, a passes task x only
    t.write_text("run,task,passed,cost\n" + "".join(f"{r},{k},{r == 'b' or k == 'x'},{i}\n"
                                                    for i, (r, k) in enumerate((r, k) for r in "ab" for k in "xyz" for _ in "12")))
    by = pd.read_csv(fk("group", "-g", "run", "-a", "n=count, pass=mean(passed), cost=sum(cost)", t))
    assert by.to_dict("list") == {"run": ["a", "b"], "n": [6, 6], "pass": [1 / 3, 1.0], "cost": [15, 51]}, by
    wide = pd.read_csv(fk("group", "-g", "task", "-p", "run", "-a", "mean(passed)", "-o", TMP / "wide.csv", t))
    assert list(wide.columns) == ["task", "a", "b"] and wide.a.tolist() == [1, 0, 0], wide
    diff = pd.read_csv(fk("rows", "-e", "gap = b - a", "-s", "gap", "-o", TMP / "gap.csv", TMP / "wide.csv"))
    assert diff.gap.tolist() == [1, 1, 0], diff
    s = TMP / "pairs.csv"
    s.write_text("B,x,y\n" + "".join(f"p,{i},{i * i}\nq,{i},{-i}\n" for i in range(5)))
    rho = pd.read_csv(fk("group", "-g", "B", "-a", "rho=spearman(x,y), r=corr(x,y)", s))
    assert np.allclose(rho.rho, [1, -1]) and np.isclose(rho.r.iloc[1], -1), rho
    pq = TMP / "t.parquet"                 # a null stays "not recorded": it is skipped, never read as 0
    pd.DataFrame({"g": ["a", "a", "b"], "v": [1.0, None, 3.0], "ok": [True, None, False]}).to_parquet(pq)
    got = pd.read_csv(fk("group", "-g", "g", "-a", "n=count, v=mean(v), ok=mean(ok)", pq))
    assert got.v.tolist() == [1.0, 3.0] and got.ok.tolist() == [1.0, 0.0] and got.n.tolist() == [2, 1], got
    overall = pd.read_csv(fk("group", "-a", "n=count, cost=max(cost)", "-o", TMP / "all.csv", t))
    assert overall.to_dict("list") == {"n": [12], "cost": [11]}, overall


def test_paired_comparison_on_hyphenated_keys():
    t = TMP / "runs.csv"                   # run ids as pivoted column names are not identifiers; no backticks needed
    t.write_text("run_id,task,r\n" + "".join(f"r-1,{k},{v}\nr-2,{k},{w}\n" for k, v, w in
                                            [("a", 1, 0), ("b", 1, 1), ("c", 0, 1), ("d", 1, 0), ("e", 1, 1)]))
    wide = fk("group", "-g", "task", "-p", "run_id", "-a", "mean(r)", "-o", TMP / "pw.csv", t)
    gaps = fk("rows", "-e", "gap = r-1 - r-2", "-w", "gap == gap", "-o", TMP / "pg.csv", wide)
    s = pd.read_csv(fk("group", "-a", "n=count, D=mean(gap), h=ci95(gap)", "-o", TMP / "ps.csv", gaps))
    picked = pd.read_csv(fk("group", "-w", "run_id in ['r-1']", "-g", "task", "-a", "v=first(r), w=last(r)", "-o", TMP / "pf.csv", t))
    assert picked.v.tolist() == [1, 1, 0, 1, 1] and (picked.v == picked.w).all(), "a name inside quotes stays text"
    from scipy.stats import t as student
    assert s.n.tolist() == [5] and s.n.dtype.kind == "i" and s.D.iloc[0] == 0.2, s
    assert np.isclose(s.h.iloc[0], student.ppf(0.975, 4) * np.std([1, 0, -1, 1, 0], ddof=1) / 5 ** 0.5), s


def test_evaluate_scores_a_csv_of_answers():
    a = TMP / "ans.csv"
    a.write_text("truth,answer\nx,x\nx,y\ny,y\ny,y\n")
    m = json.loads(fk("evaluate", "-t", "truth", "-n", "guess", a).read_text())
    assert m["accuracy"] == 0.75 and m["algo"] == "guess" and m["n_train"] is None, m


def test_chart_draws_a_png():
    t = TMP / "c.csv"
    t.write_text("algo,n_train,accuracy\nlinear,10,0.5\nlinear,100,0.7\nforest,10,0.6\nforest,100,0.8\nref,,0.75\n")
    png = fk("chart", "-x", "n_train", "-y", "accuracy", "-g", "algo", t)
    assert png.read_bytes()[:4] == b"\x89PNG"


if __name__ == "__main__":
    failed = 0
    for name, f in [(k, v) for k, v in globals().items() if k.startswith("test_")]:
        try:
            f(); print(f"pass  {name}")
        except AssertionError as e:
            failed += 1; print(f"FAIL  {name}: {e}")
    sys.exit(1 if failed else 0)
