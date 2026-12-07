#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy>=2", "pandas>=2", "pyarrow>=15", "scipy>=1.11", "scikit-learn>=1.5", "torch>=2.5", "matplotlib>=3.9"]
# ///
"""FKit's data functions: datasets, models, tables and plots.

Called as `data.py <function-script> args...` by functions/*.sh. The function's header comments are its
CLI spec (the same lines `fk sig` reads), so a function's interface is written down exactly once.
The function named after the function runs; it takes (input, opts) and returns its result:
a path (printed as `output: <path>`) or, for functions that return `text`, data on stdout.

Safety rules, applied everywhere: outputs are written atomically (temp file, then rename),
a function never writes over its own input, downloads are parsed as data (no pickle), and
subprocesses get argument lists, never shell strings.
"""
import json, sys, time
from pathlib import Path

import cli
from cli import DATA, CACHE, die, log, num, out_path, atomic, need_file


# ---- datasets: one .npz with X_train y_train X_test y_test and a JSON `meta` ----------------
def save_ds(path, Xtr, ytr, Xte, yte, meta):
    import numpy as np
    def w(t):
        with open(t, "wb") as f:
            np.savez(f, X_train=Xtr, y_train=ytr, X_test=Xte, y_test=yte, meta=np.array(json.dumps(meta)))
    return atomic(Path(path), w)


def load_ds(path):
    import numpy as np
    need_file(path, "dataset")
    try:
        z = np.load(path, allow_pickle=False)
        d = {k: z[k] for k in ("X_train", "y_train", "X_test", "y_test")}
        d["meta"] = json.loads(str(z["meta"]))
    except Exception as e:
        die(f"not an fk dataset ({e}): {path}")
    return d


def derive(d, op):
    m = dict(d["meta"]); m["history"] = m.get("history", []) + [op]
    return m


def download(url, dest: Path):
    import urllib.request
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    from progress import Bar
    req = urllib.request.Request(url, headers={"User-Agent": "fkit"})
    def w(t):
        with urllib.request.urlopen(req, timeout=120) as r, open(t, "wb") as f, \
                Bar(int(r.headers.get("Content-Length") or 0), dest.name, unit="B") as bar:
            while chunk := r.read(1 << 16):
                f.write(chunk); bar.update(len(chunk))
    return atomic(dest, w)


def read_idx(path):
    """MNIST-style IDX file (optionally gzipped), parsed as raw bytes."""
    import gzip, numpy as np
    raw = gzip.open(path).read() if str(path).endswith(".gz") else Path(path).read_bytes()
    ndim = raw[3]
    dims = [int.from_bytes(raw[4 + 4 * i: 8 + 4 * i], "big") for i in range(ndim)]
    return np.frombuffer(raw, np.uint8, offset=4 + 4 * ndim).reshape(dims)


FASHION = ["T-shirt/top", "Trouser", "Pullover", "Dress", "Coat", "Sandal", "Shirt", "Sneaker", "Bag", "Ankle boot"]
CIFAR = ["airplane", "automobile", "bird", "cat", "deer", "dog", "frog", "horse", "ship", "truck"]
DATASETS = ["mnist", "fashion-mnist", "cifar10", "digits", "iris", "wine", "breast-cancer", "california-housing"]
KERAS = "https://storage.googleapis.com/tensorflow/tf-keras-datasets/"


def fetch_dataset(name):
    import numpy as np
    c = CACHE / "raw"
    if name == "mnist":
        import io
        z = np.load(io.BytesIO(download(KERAS + "mnist.npz", c / "mnist.npz").read_bytes()), allow_pickle=False)
        return z["x_train"], z["y_train"], z["x_test"], z["y_test"], dict(task="classification", image=True, classes=[str(i) for i in range(10)])
    if name == "fashion-mnist":
        f = {k: download(KERAS + k, c / "fashion" / k) for k in
             ["train-images-idx3-ubyte.gz", "train-labels-idx1-ubyte.gz", "t10k-images-idx3-ubyte.gz", "t10k-labels-idx1-ubyte.gz"]}
        r = [read_idx(f[k]) for k in f]
        return r[0], r[1], r[2], r[3], dict(task="classification", image=True, classes=FASHION)
    if name == "cifar10":
        import tarfile
        tgz = download("https://www.cs.toronto.edu/~kriz/cifar-10-binary.tar.gz", c / "cifar-10-binary.tar.gz")
        parts = {}
        with tarfile.open(tgz) as t:           # read members as bytes; nothing is extracted or unpickled
            for m in t.getmembers():
                if m.isfile() and m.name.endswith(".bin") and "batch" in m.name:
                    rec = np.frombuffer(t.extractfile(m).read(), np.uint8).reshape(-1, 3073)
                    parts[Path(m.name).name] = (rec[:, 1:].reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1), rec[:, 0])
        tr = [parts[f"data_batch_{i}.bin"] for i in range(1, 6)]
        return (np.concatenate([a for a, _ in tr]), np.concatenate([b for _, b in tr]), *parts["test_batch.bin"],
                dict(task="classification", image=True, classes=CIFAR))
    from sklearn import datasets as skd
    from sklearn.model_selection import train_test_split
    if name == "california-housing":
        b = skd.fetch_california_housing(data_home=str(CACHE / "sklearn"))
        meta = dict(task="regression", image=False, classes=None, features=list(b.feature_names))
    else:
        b = {"digits": skd.load_digits, "iris": skd.load_iris, "wine": skd.load_wine,
             "breast-cancer": skd.load_breast_cancer}[name]()
        meta = dict(task="classification", image=name == "digits",
                    classes=[str(x) for x in b.target_names], features=[str(x) for x in getattr(b, "feature_names", [])])
    X = b.images if name == "digits" else b.data
    strat = b.target if meta["task"] == "classification" else None
    Xtr, Xte, ytr, yte = train_test_split(X.astype(np.float32), b.target, test_size=0.2, random_state=0, stratify=strat)
    return Xtr, ytr, Xte, yte, meta


def dataset_get(name, opts):
    name = name.strip().lower()
    if name not in DATASETS:
        die(f"unknown dataset {name}; one of: {', '.join(DATASETS)}")
    o = Path(opts["-o"]).expanduser() if opts.get("-o") else DATA / f"{name}.npz"
    o.parent.mkdir(parents=True, exist_ok=True)
    Xtr, ytr, Xte, yte, meta = fetch_dataset(name)
    meta = dict(name=name, history=[], **meta)
    save_ds(o, Xtr, ytr.astype("int64" if meta["task"] == "classification" else "float32"),
            Xte, yte.astype("int64" if meta["task"] == "classification" else "float32"), meta)
    log(f"{name}: train {Xtr.shape} test {Xte.shape} {Xtr.dtype}")
    return o


def ds_info(inp, opts):
    import numpy as np
    d = load_ds(inp); m = d["meta"]
    info = {"name": m.get("name"), "task": m["task"], "history": m.get("history", []),
            "X_train": list(d["X_train"].shape), "X_test": list(d["X_test"].shape), "dtype": str(d["X_train"].dtype),
            "image": m.get("image", False)}
    if m["task"] == "classification":
        cl = m.get("classes") or []
        cnt = np.bincount(d["y_train"].astype(int), minlength=len(cl))
        info["classes"] = {(cl[i] if i < len(cl) else str(i)): int(n) for i, n in enumerate(cnt)}
    else:
        y = d["y_train"]; info["y"] = {"mean": float(y.mean()), "std": float(y.std()), "min": float(y.min()), "max": float(y.max())}
    return json.dumps(info, indent=2)


def ds_sample(inp, opts):
    import numpy as np
    d = load_ds(inp)
    n, t, seed = num(opts, "-n", int), num(opts, "-t", int), num(opts, "-s", int) or 0
    rng = np.random.default_rng(seed)
    def take(X, y, k):
        if not k or k >= len(X):
            return X, y
        i = rng.permutation(len(X))[:k]; return X[i], y[i]
    Xtr, ytr = take(d["X_train"], d["y_train"], n); Xte, yte = take(d["X_test"], d["y_test"], t)
    o = out_path(inp, opts, f"_n{len(Xtr)}.npz")
    return save_ds(o, Xtr, ytr, Xte, yte, derive(d, f"sample n={len(Xtr)} t={len(Xte)} seed={seed}"))


def csv_to_ds(inp, opts):
    """Columns of a CSV as features: numbers as they are, categories one-hot, free text as TF-IDF word
    features (fit on the training rows only). -T gives a test CSV instead of a random split."""
    import numpy as np, pandas as pd
    from sklearn.model_selection import train_test_split
    need_file(inp, "csv")
    df = pd.read_csv(inp)
    tgt = opts["-t"] or df.columns[-1]
    if tgt not in df.columns:
        die(f"no column {tgt}; columns: {', '.join(map(str, df.columns))}")
    cols = [c.strip() for c in opts.get("-c", "").split(",") if c.strip()] or [c for c in df.columns if c != tgt]
    if bad := [c for c in cols if c not in df.columns]:
        die(f"no column {', '.join(bad)}; columns: {', '.join(map(str, df.columns))}")
    seed = num(opts, "-s", int) or 0
    if opts.get("-T"):
        need_file(opts["-T"], "csv")
        te = pd.read_csv(opts["-T"])
        if missing := [c for c in cols + [tgt] if c not in te.columns]:
            die(f"test CSV lacks {', '.join(missing)}")
        tr = df
    else:
        y0 = df[tgt]
        strat = y0 if (not pd.api.types.is_numeric_dtype(y0) and y0.value_counts().min() >= 2) else None
        tr, te = train_test_split(df, test_size=num(opts, "-f") or 0.2, random_state=seed, stratify=strat)
    cls = (not pd.api.types.is_numeric_dtype(tr[tgt])) or (pd.api.types.is_integer_dtype(tr[tgt]) and tr[tgt].nunique() <= 20)
    def is_text(c):
        v = tr[c].dropna().astype(str)
        return not pd.api.types.is_numeric_dtype(tr[c]) and (v.nunique() > 0.5 * len(v) or v.str.len().median() > 40)
    text = [c for c in cols if is_text(c)]
    plain = [c for c in cols if c not in text]
    parts_tr, parts_te, names = [], [], []
    if plain:
        both = pd.get_dummies(pd.concat([tr[plain], te[plain]]), dummy_na=False).astype(np.float32)
        both = both.fillna(both.mean())
        parts_tr.append(both.iloc[:len(tr)].to_numpy()); parts_te.append(both.iloc[len(tr):].to_numpy()); names += list(map(str, both.columns))
    vocab = int(num(opts, "-v", int) or 2000)
    for c in text:
        from sklearn.feature_extraction.text import TfidfVectorizer
        v = TfidfVectorizer(max_features=vocab, ngram_range=(1, 2), sublinear_tf=True, min_df=2)
        parts_tr.append(v.fit_transform(tr[c].fillna("").astype(str)).toarray().astype(np.float32))
        parts_te.append(v.transform(te[c].fillna("").astype(str)).toarray().astype(np.float32))
        names += [f"{c}:{w}" for w in v.get_feature_names_out()]
    Xtr, Xte = np.hstack(parts_tr), np.hstack(parts_te)
    meta = dict(name=Path(inp).stem, history=[f"from csv target={tgt}" + (f" text={','.join(text)}" if text else "")], image=False,
                task="classification" if cls else "regression", features=names)
    if cls:
        uniq = sorted(set(tr[tgt].astype(str)) | set(te[tgt].astype(str)))
        idx = {u: i for i, u in enumerate(uniq)}
        ytr = np.array([idx[str(v)] for v in tr[tgt]], "int64"); yte = np.array([idx[str(v)] for v in te[tgt]], "int64"); meta["classes"] = uniq
    else:
        ytr, yte = tr[tgt].to_numpy(np.float32), te[tgt].to_numpy(np.float32); meta["classes"] = None
    log(f"{meta['task']}: {Xtr.shape[1]} features" + (f" (TF-IDF from {', '.join(text)})" if text else "") + f", {len(Xtr)} train / {len(Xte)} test")
    return save_ds(out_path(inp, opts, ".npz"), Xtr, ytr, Xte, yte, meta)


# ---- models -------------------------------------------------------------------------------
def device():
    import torch
    return "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"


def prep(X, model, flat):
    import numpy as np
    X = X.astype(np.float32)
    if model["scale255"]:
        X = X / 255.0
    if flat:
        X = X.reshape(len(X), -1)
        return X if "scale" not in model else (X - model["scale"][0]) / model["scale"][1]
    return X[:, None] if X.ndim == 3 else X.transpose(0, 3, 1, 2)    # NCHW


def net(arch):
    import torch.nn as nn
    if arch["kind"] == "mlp":
        return nn.Sequential(nn.Linear(arch["d"], 256), nn.ReLU(), nn.Dropout(0.2),
                             nn.Linear(256, 128), nn.ReLU(), nn.Linear(128, arch["out"]))
    c, h, w = arch["chw"]
    return nn.Sequential(nn.Conv2d(c, 32, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
                         nn.Conv2d(32, 64, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2), nn.Flatten(),
                         nn.Linear(64 * (h // 4) * (w // 4), 128), nn.ReLU(), nn.Dropout(0.3), nn.Linear(128, arch["out"]))


def fit_torch(model, X, y, epochs, seed):
    import torch
    torch.manual_seed(seed)
    cls = model["task"] == "classification"
    arch = {"kind": model["algo"], "out": len(model["classes"]) if cls else 1}
    if arch["kind"] == "mlp":
        arch["d"] = X.shape[1]
    else:
        arch["chw"] = list(X.shape[1:])
    if not cls:
        model["y_mean"], model["y_std"] = float(y.mean()), float(y.std() or 1.0)
        y = (y - model["y_mean"]) / model["y_std"]
    dev = device(); m = net(arch).to(dev)
    opt = torch.optim.Adam(m.parameters(), 1e-3)
    lossf = torch.nn.CrossEntropyLoss() if cls else torch.nn.MSELoss()
    Xt = torch.from_numpy(X); yt = torch.from_numpy(y.astype("int64" if cls else "float32"))
    g = torch.Generator().manual_seed(seed)
    from progress import Bar
    for ep in range(epochs):
        m.train(); perm = torch.randperm(len(Xt), generator=g); tot = 0.0
        with Bar(len(Xt), f"epoch {ep + 1}/{epochs}") as bar:
            for i in range(0, len(Xt), 128):
                idx = perm[i:i + 128]; xb, yb = Xt[idx].to(dev), yt[idx].to(dev)
                out = m(xb); out = out if cls else out.squeeze(1)
                loss = lossf(out, yb); opt.zero_grad(); loss.backward(); opt.step(); tot += loss.item() * len(idx)
                bar.update(len(idx), f"loss {tot / (i + len(idx)):.4f}")
    model["loss"] = tot / len(Xt)
    model["arch"] = arch
    model["state"] = {k: v.detach().cpu().numpy() for k, v in m.state_dict().items()}   # plain arrays


def train(inp, opts):
    import numpy as np
    d = load_ds(inp); meta = d["meta"]; algo = opts["-a"]
    seed, epochs, k = num(opts, "-s", int) or 0, num(opts, "-e", int) or 5, num(opts, "-k", int) or 5
    cls = meta["task"] == "classification"
    if algo == "cnn" and not (meta.get("image") and d["X_train"].ndim >= 3 and cls):
        die("cnn needs an image classification dataset (try mlp)")
    model = {"fk": "model", "algo": algo, "task": meta["task"], "classes": meta.get("classes"),
             "dataset": str(Path(inp).resolve()),
             "scale255": d["X_train"].dtype == np.uint8}
    X = prep(d["X_train"], model, flat=algo != "cnn"); y = d["y_train"]
    if algo in ("linear", "knn", "mlp"):                    # scale-sensitive: standardize, fit on train only
        mu, sd = X.mean(0), X.std(0); sd[sd < 1e-8] = 1.0
        model["scale"] = (mu, sd); X = (X - mu) / sd
    if cls and not model["classes"]:
        model["classes"] = [str(i) for i in range(int(y.max()) + 1)]
    if sys.stderr.isatty():
        log(f"training {algo} on {meta.get('name')} ({len(X)} examples, {meta['task']})")
    t0 = time.time()
    if algo in ("mlp", "cnn"):
        fit_torch(model, X, y, epochs, seed)
    else:
        from sklearn import ensemble, linear_model, neighbors
        est = {("linear", True): lambda: linear_model.LogisticRegression(max_iter=500),
               ("linear", False): lambda: linear_model.Ridge(),
               ("knn", True): lambda: neighbors.KNeighborsClassifier(k, n_jobs=-1),
               ("knn", False): lambda: neighbors.KNeighborsRegressor(k, n_jobs=-1),
               ("forest", True): lambda: ensemble.RandomForestClassifier(200, n_jobs=-1, random_state=seed),
               ("forest", False): lambda: ensemble.RandomForestRegressor(200, n_jobs=-1, random_state=seed)}[(algo, cls)]()
        model["est"] = est.fit(X, y)
    model["train_seconds"] = round(time.time() - t0, 2)
    model["n_train"] = int(len(X))
    loss = f", loss {model['loss']:.2f}" if "loss" in model else ""
    log(f"{algo}: {len(X):,} examples{f', {epochs} epochs' if algo in ('mlp', 'cnn') else ''}{loss}, {model['train_seconds']} s")
    o = out_path(inp, opts, f".{algo}.model")
    import pickle
    def w(t):
        with open(t, "wb") as f:
            pickle.dump(model, f)
    return atomic(o, w)


def load_model(p):
    import pickle
    need_file(p, "model")
    with open(p, "rb") as f:
        if f.read(2)[:1] != b"\x80":
            die(f"not an fk model: {p}")
        f.seek(0)
        m = pickle.load(f)      # only load models you made: a pickle can run code
    if not isinstance(m, dict) or m.get("fk") != "model":
        die(f"not an fk model: {p}")
    return m


def predict_arrays(model, X):
    if "est" in model:
        Xp = prep(X, model, flat=True); p = model["est"].predict(Xp)
        prob = model["est"].predict_proba(Xp) if hasattr(model["est"], "predict_proba") else None
        return p, prob
    import torch
    m = net(model["arch"]); m.load_state_dict({k: torch.from_numpy(v) for k, v in model["state"].items()}); m.eval()
    dev = device(); m.to(dev)
    Xt = torch.from_numpy(prep(X, model, flat=model["algo"] != "cnn")); outs = []
    with torch.no_grad():
        for i in range(0, len(Xt), 1024):
            outs.append(m(Xt[i:i + 1024].to(dev)).cpu())
    out = torch.cat(outs)
    if model["task"] == "classification":
        prob = torch.softmax(out, 1).numpy(); return prob.argmax(1), prob
    return out.squeeze(1).numpy() * model["y_std"] + model["y_mean"], None


def eval_data(model, opts):
    p = opts.get("-d") or model["dataset"]
    d = load_ds(p)
    if d["meta"]["task"] != model["task"]:
        die(f"model is {model['task']} but {p} is {d['meta']['task']}")
    return p, d


def evaluate_answers(inp, opts):
    """A CSV of answers (decide's, or anyone's) scored against a truth column, as a model's metrics."""
    import pandas as pd
    from sklearn import metrics as M
    df = pd.read_csv(inp)
    t, p = opts.get("-t"), opts.get("-p") or "answer"
    for c in (t, p):
        if not c or c not in df.columns:
            die(f"scoring a CSV needs -t truth and -p answer columns; columns: {', '.join(df.columns)}")
    y, yp = df[t].astype(str), df[p].fillna("").astype(str)
    cl = sorted(set(y) | set(yp) - {""})
    r = {"fk": "metrics", "model": str(Path(inp).resolve()), "dataset": str(Path(inp).resolve()), "dataset_name": Path(inp).stem,
         "history": [f"answers {p} vs {t}"], "algo": opts.get("-n") or p, "task": "classification", "n_test": int(len(y)),
         "n_train": None, "train_seconds": None,
         "accuracy": round(float(M.accuracy_score(y, yp)), 4), "macro_f1": round(float(M.f1_score(y, yp, average="macro", labels=sorted(set(y)))), 4),
         "classes": cl, "confusion": M.confusion_matrix(y, yp, labels=cl).tolist()}
    try:
        side = json.loads(Path(inp).with_suffix(".json").read_text())
        u = side.get("usage", {})
        r["seconds"] = side.get("seconds")
        r["usd"] = round(u.get("cost_usd") or u.get("input_tokens", 0) * 0.042e-6, 4) if u else None
    except (OSError, ValueError):
        pass
    log(f"{r['algo']}: accuracy {r['accuracy']:.4f}, macro-F1 {r['macro_f1']:.4f} on {r['n_test']:,} answers")
    o = out_path(inp, opts, ".metrics.json")
    return atomic(o, lambda f: Path(f).write_text(json.dumps(r, indent=2)))


def evaluate(inp, opts):
    import numpy as np
    from sklearn import metrics as M
    if inp.endswith((".csv", ".tsv")):
        return evaluate_answers(inp, opts)
    model = load_model(inp); dp, d = eval_data(model, opts)
    yp, _ = predict_arrays(model, d["X_test"]); y = d["y_test"]
    r = {"fk": "metrics", "model": str(Path(inp).resolve()), "dataset": str(Path(dp).resolve()),
         "dataset_name": d["meta"].get("name"), "history": d["meta"].get("history", []), "algo": model["algo"],
         "task": model["task"], "n_test": int(len(y)), "n_train": model.get("n_train"), "train_seconds": model.get("train_seconds")}
    if model["task"] == "classification":
        r.update(accuracy=round(float(M.accuracy_score(y, yp)), 4),
                 macro_f1=round(float(M.f1_score(y, yp, average="macro")), 4),
                 classes=model["classes"],
                 confusion=M.confusion_matrix(y, yp, labels=list(range(len(model["classes"])))).tolist())
        log(f"{model['algo']}: accuracy {r['accuracy']:.4f}, macro-F1 {r['macro_f1']:.4f} on {r['n_test']:,} test rows")
    else:
        r.update(rmse=round(float(np.sqrt(M.mean_squared_error(y, yp))), 4),
                 mae=round(float(M.mean_absolute_error(y, yp)), 4), r2=round(float(M.r2_score(y, yp)), 4))
        log(f"{model['algo']}: RMSE {r['rmse']}, R² {r['r2']} on {r['n_test']:,} test rows")
    o = out_path(inp, opts, f".{Path(dp).stem}.metrics.json" if opts.get("-d") else ".metrics.json")
    return atomic(o, lambda t: Path(t).write_text(json.dumps(r, indent=2)))


def predict(inp, opts):
    import pandas as pd
    model = load_model(inp); dp, d = eval_data(model, opts)
    yp, prob = predict_arrays(model, d["X_test"])
    df = pd.DataFrame({"y_true": d["y_test"], "y_pred": yp})
    if model["task"] == "classification":
        cl = model["classes"]; df["true_label"] = [cl[i] for i in df.y_true]; df["pred_label"] = [cl[int(i)] for i in df.y_pred]
        if prob is not None:
            df["confidence"] = prob.max(1).round(4)
    o = out_path(inp, opts, ".predictions.csv")
    return atomic(o, lambda t: df.to_csv(t, index_label="i"))


def leaderboard(inp, opts):
    import pandas as pd
    if not Path(inp).is_dir():
        die(f"not a folder: {inp}")
    rows = []
    for p in sorted(Path(inp).rglob("*.metrics.json")):
        try:
            r = json.loads(p.read_text())
        except json.JSONDecodeError:
            continue
        if r.get("fk") != "metrics":
            continue
        rows.append({"dataset": r.get("dataset_name"), "prep": " → ".join(h.split(" (")[0] for h in r.get("history", [])) or "-",
                     "algo": r["algo"], "accuracy": r.get("accuracy"), "macro_f1": r.get("macro_f1"),
                     "rmse": r.get("rmse"), "r2": r.get("r2"), "n_train": r.get("n_train"), "n_test": r["n_test"],
                     "train_s": r.get("train_seconds"), "file": str(p.relative_to(inp))})
    if not rows:
        die(f"no *.metrics.json under {inp} (run fk evaluate first)")
    df = pd.DataFrame(rows).dropna(axis=1, how="all")
    df = df.sort_values([c for c in ("dataset", "accuracy", "r2") if c in df], ascending=[True] + [False] * (len([c for c in ("accuracy", "r2") if c in df])))
    view = df[[c for c in ("algo", "n_train", "accuracy", "macro_f1", "rmse", "r2", "train_s") if c in df]].copy()
    if "n_train" in view:
        view["n_train"] = view["n_train"].map(lambda v: "-" if pd.isna(v) else f"{v:,.0f}")
    by = "accuracy" if "accuracy" in view else "r2" if "r2" in view else None
    if by:
        view = view.sort_values(by, ascending=False)
    log(f"{len(df)} models" + (f", best 8" if len(df) > 8 else "") + "\n" + view.head(8).to_string(index=False, na_rep="-"))
    o = Path(opts["-o"]).expanduser() if opts.get("-o") else Path(inp) / "leaderboard.csv"
    return atomic(o, lambda t: df.to_csv(t, index=False))


# ---- tables: a first look, groups, and a picture -------------------------------------------
TABLE = (".csv", ".tsv", ".parquet")


def read_table(p):
    """A CSV, TSV or Parquet file as a DataFrame. Parquet keeps its types: booleans, timestamps, and nulls that mean
    "not recorded"."""
    import pandas as pd
    if Path(p).suffix.lower() not in TABLE:
        die(f"not a table (.csv, .tsv, .parquet): {p}")
    need_file(p, "table")
    if p.lower().endswith(".parquet"):
        return pd.read_parquet(p)
    return pd.read_csv(p, sep="\t" if p.lower().endswith(".tsv") else ",")


def _columns(df, names, what="column"):
    if bad := [c for c in names if c not in df.columns]:
        die(f"no {what} {', '.join(bad)}; columns: {', '.join(map(str, df.columns))}")


def quoted(expr, columns):
    """An expression with column names that are not identifiers (r-20261206-1939, gpt-6.2-sol) in backticks, as
    pandas needs them; names already in backticks, and text inside string literals, are left alone."""
    import re
    names = sorted((str(c) for c in columns if not str(c).isidentifier()), key=len, reverse=True)
    if not names:
        return expr
    parts = re.split(r"(`[^`]*`|'[^']*'|\"[^\"]*\")", expr)     # odd parts: already quoted, or string literals
    pat = re.compile("|".join(rf"(?<![\w`.-]){re.escape(n)}(?![\w`-])" for n in names))
    return "".join(x if i % 2 else pat.sub(lambda m: f"`{m[0]}`", x) for i, x in enumerate(parts))


def query(df, where):
    try:
        return df.query(quoted(where, df.columns), engine="python")
    except Exception as e:
        die(f"-w {where!r}: {e}")


def add_columns(df, exprs):
    """New columns from expressions over the others: "gap = b - a; ratio = gpt / claude"."""
    for e in (x.strip() for x in (exprs or "").split(";")):
        if not e:
            continue
        if "=" not in e:
            die(f"-e {e!r}: write name = expression")
        try:
            df = df.eval(quoted(e, df.columns), engine="python")
        except Exception as err:
            die(f"-e {e!r}: {err}")
    return df


def _numeric(s):
    """Booleans as 1/0 (nulls stay null), so mean(passed) is a pass rate."""
    import pandas as pd
    if pd.api.types.is_bool_dtype(s) or (s.dtype == object and set(s.dropna().unique()) <= {True, False}):
        return s.map({True: 1.0, False: 0.0, "True": 1.0, "False": 0.0})
    return s


AGG1 = {"mean", "median", "sum", "min", "max", "std", "ci95", "nunique", "first", "last", "count"}
AGG2 = {"corr", "spearman"}


def _aggregates(spec_, df):
    """ "n=count, pass=mean(passed), rho=spearman(x,y)" -> [(name, fn, [cols])]. A name defaults to fn_col."""
    import re
    out = []
    for part in re.split(r",\s*(?![^()]*\))", spec_ or "count"):
        m = re.fullmatch(r"\s*(?:(\w+)\s*=\s*)?(\w+)\s*(?:\(([^)]*)\))?\s*", part)
        if not m:
            die(f"-a {part!r}: write name=fn(column), e.g. pass=mean(passed)")
        name, fn, args = m[1], m[2], [a.strip() for a in (m[3] or "").split(",") if a.strip()]
        if fn not in AGG1 | AGG2:
            die(f"-a {part!r}: unknown {fn}; one of {', '.join(sorted(AGG1 | AGG2))}")
        if fn in AGG2 and len(args) != 2 or fn in AGG1 - {"count"} and len(args) != 1:
            die(f"-a {part!r}: {fn} takes {2 if fn in AGG2 else 1} column{'s' * (fn in AGG2)}")
        _columns(df, args)
        out.append((name or "_".join([fn] + args), fn, args))
    return out


def _apply(g, aggs):
    row = {}
    for name, fn, args in aggs:
        if fn == "count":
            row[name] = len(g) if not args else int(g[args[0]].notna().sum())
        elif fn in AGG2:
            x, y = _numeric(g[args[0]]), _numeric(g[args[1]])
            ok = x.notna() & y.notna()
            row[name] = x[ok].corr(y[ok], method="spearman" if fn == "spearman" else "pearson") if ok.sum() > 1 else None
        elif fn == "ci95":                                # half-width of the t-based 95% interval of the mean
            from scipy.stats import t as student
            x = _numeric(g[args[0]]).dropna(); n = len(x)
            row[name] = float(student.ppf(0.975, n - 1) * x.std() / n ** 0.5) if n > 1 else None
        elif fn in ("first", "last"):                     # the first or last recorded value
            col = g[args[0]].dropna()
            v = (col.iloc[0] if fn == "first" else col.iloc[-1]) if len(col) else None
            row[name] = v.item() if hasattr(v, "item") else v
        else:
            col = g[args[0]]
            v = getattr(col if fn == "nunique" else _numeric(col), fn)()
            row[name] = v.item() if hasattr(v, "item") else v
    return row


def group(inp, opts):
    """One row per group with aggregates; -p turns one key's values into columns, for paired comparisons."""
    import pandas as pd
    df = add_columns(read_table(inp), opts.get("-e"))
    if opts.get("-w"):
        df = query(df, opts["-w"])
    keys = [c.strip() for c in (opts.get("-g") or "").split(",") if c.strip()]
    pivot = (opts.get("-p") or "").strip()
    _columns(df, keys + ([pivot] if pivot else []))
    aggs = _aggregates(opts.get("-a"), df)
    by = keys + ([pivot] if pivot else [])
    if by:                                               # plain rows keep each aggregate's own type (a count stays whole)
        out = pd.DataFrame([{**dict(zip(by, k if isinstance(k, tuple) else (k,))), **_apply(g, aggs)}
                            for k, g in df.groupby(by, dropna=False, sort=True)])
    else:
        out = pd.DataFrame([_apply(df, aggs)])
    if pivot:
        names = [a[0] for a in aggs]
        out = out.pivot_table(index=keys or None, columns=pivot, values=names, aggfunc="first", dropna=False)
        out.columns = [str(v) if len(names) == 1 else f"{n}:{v}" for n, v in out.columns]
        out = out.reset_index() if keys else out.reset_index(drop=True)
    out = out.infer_objects()
    if opts.get("-s"):
        c = opts["-s"].lstrip("+"); _columns(out, [c])
        out = out.sort_values(c, ascending=opts["-s"].startswith("+"))
    log(f"{len(out):,} group{'s' * (len(out) != 1)} from {len(df):,} rows")
    log(out.head(20).to_string(index=False, max_colwidth=40, float_format=lambda v: f"{v:.4g}"))
    o = out_path(inp, opts, ".group.csv")
    return atomic(o, lambda t: out.to_csv(t, index=False))


def profile(inp, opts):
    """Each column of a CSV: its kind, gaps, distinct values, common values, and numbers or text lengths."""
    import pandas as pd
    df = read_table(inp)
    cols, lines = {}, []
    for c in df.columns:
        s = df[c]; n_u = int(s.nunique())
        info = {"missing": int(s.isna().sum()), "distinct": n_u}
        number = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)  # True/False is a category
        if number and not s.notna().any():
            info["kind"] = "number"; desc = "number, no values"
        elif number:
            q = s.describe()
            info.update(kind="number", min=float(q["min"]), median=float(s.median()), mean=round(float(q["mean"]), 4), max=float(q["max"]))
            desc = f"number {info['min']:g} to {info['max']:g}, median {info['median']:g}"
        else:
            L = s.dropna().astype(str).str.len()
            text = n_u > 0.5 * len(s) or (L.median() if len(L) else 0) > 40
            info["kind"] = "text" if text else "category"
            top = s.value_counts().head(5)
            info["top"] = {str(k): int(v) for k, v in top.items()}
            if text:
                info["length"] = {"median": float(L.median()), "max": int(L.max())}
                desc = f"text, {int(L.min())}–{int(L.max())} chars (median {int(L.median())})"
            else:
                if n_u <= 200:
                    info["values"] = {str(k): int(v) for k, v in s.value_counts().sort_index().items()}
                desc = f"{n_u} values: "
                for k, v in info["top"].items():                 # as many common values as fit one line
                    part = f"{k} {100 * v / len(s):.0f}%"
                    if len(f"  {c}: {desc}{part}") > 80 and not desc.endswith(": "):
                        desc += "…"; break
                    desc += part + ", "
                desc = desc.rstrip(", ")
        if info["missing"]:
            desc += f", {info['missing']} missing"
        cols[str(c)] = info; lines.append(f"  {c}: {desc}")
    dup = int(df.duplicated().sum())
    r = {"fk": "profile", "file": str(Path(inp).resolve()), "rows": len(df), "duplicates": dup, "columns": cols}
    log(f"{len(df):,} rows, {len(df.columns)} columns" + (f", {dup} duplicate rows" if dup else ""))
    log("\n".join(lines))
    o = out_path(inp, opts, ".profile.json")
    return atomic(o, lambda t: Path(t).write_text(json.dumps(r, indent=2)))


def rows(inp, opts):
    """The rows of a table that meet a condition, sorted, with chosen and computed columns: a queue to work through."""
    df = add_columns(read_table(inp), opts.get("-e")); total = len(df)
    if opts.get("-w"):
        df = query(df, opts["-w"])
    if opts.get("-s"):
        c = opts["-s"].lstrip("+")
        if c not in df.columns:
            die(f"no column {c}; columns: {', '.join(df.columns)}")
        df = df.sort_values(c, ascending=opts["-s"].startswith("+"))
    if opts.get("-c"):
        keep = [c.strip() for c in opts["-c"].split(",")]
        if bad := [c for c in keep if c not in df.columns]:
            die(f"no column {', '.join(bad)}; columns: {', '.join(df.columns)}")
        df = df[keep]
    found = len(df)
    if n := num(opts, "-n", int):
        df = df.head(n)
    log(f"{found:,} of {total:,} rows" + (f", kept the first {len(df):,}" if len(df) < found else ""))
    log(df.head(5).to_string(index=False, max_colwidth=50))
    o = out_path(inp, opts, ".rows.csv")
    return atomic(o, lambda t: df.to_csv(t, index=False))


def join(inp, opts):
    """Two CSVs side by side: matched on a key column, or row by row when there is none."""
    import pandas as pd
    a, b = read_table(inp), read_table(opts.get("-w") or "")
    take = [c.strip() for c in (opts.get("-c") or "").split(",") if c.strip()] or list(b.columns)
    key = opts.get("-k")
    if bad := [c for c in take + ([key] if key else []) if c not in b.columns]:
        die(f"{opts['-w']} has no column {', '.join(bad)}; columns: {', '.join(b.columns)}")
    if key:
        if key not in a.columns:
            die(f"{inp} has no column {key}")
        out = a.merge(b[[key] + [c for c in take if c != key]], on=key, how="left", suffixes=("", "_2"))
    else:
        if len(a) != len(b):
            die(f"row by row needs the same number of rows ({len(a)} and {len(b)}); give a key with -k")
        extra = b[take].copy(); extra.columns = [c if c not in a.columns else f"{c}_2" for c in take]
        out = pd.concat([a.reset_index(drop=True), extra.reset_index(drop=True)], axis=1)
    log(f"{len(out):,} rows, {len(out.columns)} columns: {', '.join(map(str, out.columns))}")
    o = out_path(inp, opts, ".join.csv")
    return atomic(o, lambda t: out.to_csv(t, index=False))


SERIES = ["#2a6fdb", "#e0731a", "#1f9d6b", "#8b55d6"]       # fixed order; a fifth series folds into small multiples


def _style(ax, title):
    ax.spines[["top", "right"]].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors="#555555", labelsize=9)
    ax.grid(axis="y", color="#eeeeee", linewidth=0.8); ax.set_axisbelow(True)
    if title:
        ax.figure.suptitle(title, x=0.015, ha="left", fontsize=11, color="#222222")


def chart(inp, opts):
    """A CSV as a bar or line chart (grouped and aggregated if asked), or a model's metrics as its top confusions."""
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt, numpy as np, pandas as pd
    need_file(inp, "file")
    title, kind = opts.get("-t") or "", opts.get("-k") or "auto"
    o = out_path(inp, opts, ".png")
    if inp.endswith(".json"):
        r = json.loads(Path(inp).read_text())
        if "confusion" not in r:
            die("a JSON chart needs a metrics file with a confusion matrix (fk evaluate)")
        C, cl = np.array(r["confusion"]), r["classes"]
        np.fill_diagonal(C, 0)
        idx = np.dstack(np.unravel_index(np.argsort(-C, axis=None), C.shape))[0][: int(num(opts, "-n", int) or 10)]
        pairs = [(f"{cl[i]}  →  {cl[j]}", int(C[i, j])) for i, j in idx if C[i, j] > 0][::-1]
        fig, ax = plt.subplots(figsize=(7, 0.32 * len(pairs) + 1.0), dpi=150)
        ax.barh([p[0] for p in pairs], [p[1] for p in pairs], color=SERIES[0], height=0.6)
        _style(ax, title or f"Most common mistakes · {r['algo']} · true → predicted"); ax.grid(axis="x", color="#eeeeee"); ax.grid(axis="y", visible=False)
        ax.xaxis.get_major_locator().set_params(integer=True)
        ax.tick_params(axis="y", labelsize=8)
        shown = "most common mistakes, true → predicted:\n" + "\n".join(f"  {n:>4}  {a}" for a, n in pairs[::-1][:5])
    else:
        df = pd.read_csv(inp)
        x, ys, g, agg = opts.get("-x"), [c for c in (opts.get("-y") or "").split(",") if c], opts.get("-g"), opts.get("-a") or ""
        for c in [x, g, *ys]:
            if c and c not in df.columns:
                die(f"no column {c}; columns: {', '.join(df.columns)}")
        x = x or df.columns[0]
        if not ys:
            ys = [c for c in df.columns if c not in (x, g) and pd.api.types.is_numeric_dtype(df[c])][:1]
        numeric_x = pd.api.types.is_numeric_dtype(df[x])
        if agg or (not numeric_x and df[x].duplicated().any()):          # group: one bar per value of x
            keys = [x] + ([g] if g else [])
            if not ys or agg == "count":
                t = df.groupby(keys).size().rename("count").reset_index(); ys = ["count"]
            else:
                t = df.groupby(keys)[ys].agg(agg or "mean").reset_index()
            df = t
        elif len(ys) > 1 and not g:
            df = df[[x, *ys]]
        if kind == "auto":
            kind = "line" if numeric_x and df[x].nunique() > 2 else "bar"
        fig, ax = plt.subplots(figsize=(7, 3.8), dpi=150)
        if kind == "line":
            ref = df[df[x].isna()] if g else df.iloc[0:0]
            for k, (name, part) in enumerate(df.dropna(subset=[x]).groupby(g) if g else [(ys[0], df)]):
                part = part.sort_values(x)
                ax.plot(part[x], part[ys[0]], marker="o", markersize=4, linewidth=2, color=SERIES[k % 4], label=str(name))
            for _, rr in ref.iterrows():                                  # a series with no x: a reference line
                ax.axhline(rr[ys[0]], color="#777777", linestyle="--", linewidth=1.2)
                ax.annotate(f"{rr[g]} (no training)", (0.01, rr[ys[0]]), xycoords=("axes fraction", "data"), xytext=(0, 4),
                            textcoords="offset points", fontsize=8, color="#555555")
            if df[x].dropna().min() > 0 and df[x].max() / max(df[x].dropna().min(), 1e-9) >= 10:
                from matplotlib.ticker import FuncFormatter
                ax.set_xscale("log"); vals = sorted(df[x].dropna().unique())
                ax.set_xticks(vals); ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}")); ax.minorticks_off()
            ax.set_xlabel(x, color="#555555", fontsize=9); ax.set_ylabel(ys[0], color="#555555", fontsize=9)
            if g and df[g].nunique() > 1:
                ax.legend(frameon=False, fontsize=8, loc="lower right")
            shown = (df.pivot_table(index=x, columns=g, values=ys[0], dropna=False).T if g else df.set_index(x)[[ys[0]]].T)
        else:
            if g or len(ys) > 1:
                t = (df.pivot_table(index=x, columns=g, values=ys[0], aggfunc="sum").fillna(0) if g else df.set_index(x)[ys[:4]])
                t = t.loc[t.sum(axis=1).sort_values(ascending=False).index[:15]]
                w = 0.8 / len(t.columns)
                for k, c in enumerate(t.columns[:4]):
                    ax.bar(np.arange(len(t)) + k * w - 0.4 + w / 2, t[c], width=w * 0.92, color=SERIES[k], label=str(c))
                ax.set_xticks(range(len(t)), [str(v) for v in t.index], rotation=30, ha="right")
                ax.legend(frameon=False, fontsize=8)
                shown = t
            else:
                t = df.sort_values(ys[0], ascending=False).head(15) if not numeric_x else df.sort_values(x)
                ax.bar([str(v) for v in t[x]], t[ys[0]], color=SERIES[0], width=0.65)
                ax.tick_params(axis="x", rotation=30)
                for lab in ax.get_xticklabels():
                    lab.set_ha("right")
                shown = t.set_index(x)[[ys[0]]]
            ax.set_ylabel(" / ".join(ys[:4]) if not agg or agg == "count" else f"{agg} of {', '.join(ys[:4])}", color="#555555", fontsize=9)
        _style(ax, title)
        if not isinstance(shown, str):                    # the picture in a few lines of text, for a reader who can't see it
            what = f"{agg} of {', '.join(ys[:4])}" if agg and agg != "count" else ", ".join(ys[:4])
            more = f"  (first 8 of {len(shown)})" if len(shown) > 8 else ""
            shown = shown.head(8).iloc[:, :6].round(2)
            label = lambda v: "none" if pd.isna(v) else f"{v:,.0f}" if isinstance(v, float) and v == int(v) else str(v)
            shown.index, shown.columns = [label(v) for v in shown.index], [label(v) for v in shown.columns]
            shown = f"{kind}: {what} by {x}{f' and {g}' if g else ''}{more}\n" + "\n".join(
                "  " + l for l in shown.to_string(na_rep="").splitlines())
    log(shown)
    fig.tight_layout()
    atomic(o, lambda t: fig.savefig(t, format="png"))
    plt.close(fig)
    return o


# ---- orderings ----------------------------------------------------------------------------
def score(inp, opts):
    from scipy.stats import kendalltau
    if Path(inp).is_dir():                                   # a shuffled folder: its order sits beside it
        inp = str(Path(inp)) + ".json"
    need_file(inp, "run JSON")
    truth = json.loads(Path(inp).read_text()).get("permutation")
    if not isinstance(truth, list):
        die(f"no permutation in {inp}")
    if not opts["-p"]:
        die("needs a submission (-p submission.json)")
    need_file(opts["-p"], "submission")
    try:
        sub = json.loads(Path(opts["-p"]).read_text())
    except json.JSONDecodeError as e:
        die(f"submission is not JSON ({e})")
    sub = sub.get("submission") if isinstance(sub, dict) else sub
    n = len(truth)
    if not (isinstance(sub, list) and all(type(x) is int for x in sub) and sorted(sub) == list(range(n))):
        die(f"submission is not a permutation of 0..{n - 1}")
    pos = {o: i for i, o in enumerate(truth)}              # true position -> file
    pairs = sum(sub[pos[k + 1]] == sub[pos[k]] + 1 for k in range(n - 1))
    return json.dumps({"n": n, "exact": round(sum(a == b for a, b in zip(sub, truth)) / n, 4),
                       "adjacent": round(pairs / (n - 1), 4) if n > 1 else 1.0,
                       "kendall_tau": round(float(kendalltau(truth, sub).statistic), 4) if n > 1 else 1.0})


# ---- main ---------------------------------------------------------------------------------
def run(script, argv):
    return cli.run(script, argv, globals())


if __name__ == "__main__":
    cli.main(globals())
