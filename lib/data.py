#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy>=2", "pandas>=2", "scikit-learn>=1.5", "torch>=2.5", "matplotlib>=3.9"]
# ///
"""FKit's data tools: datasets, models, tables and plots.

Called as `data.py <tool-script> args...` by tools/*.sh. The tool's header comments are its
CLI spec (the same lines the GUI reads), so a tool's interface is written down exactly once.
The function named after the tool runs; it takes (input, opts) and returns its result:
a path (printed as `output: <path>`) or, for tools that return `text`, data on stdout.

Safety rules, applied everywhere: outputs are written atomically (temp file, then rename),
a tool never writes over its own input, downloads are parsed as data (no pickle), and
subprocesses get argument lists, never shell strings.
"""
import json, time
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


def ds_scale(inp, opts):
    import numpy as np
    d = load_ds(inp); how = opts["-m"]
    Xtr, Xte = d["X_train"].astype(np.float32), d["X_test"].astype(np.float32)
    if how == "standard":
        mu, sd = Xtr.mean(0), Xtr.std(0); sd[sd < 1e-8] = 1.0
        f = lambda X: (X - mu) / sd
    else:
        lo, hi = Xtr.min(0), Xtr.max(0); rg = hi - lo; rg[rg < 1e-8] = 1.0
        f = lambda X: (X - lo) / rg
    o = out_path(inp, opts, f"_{how}.npz")
    return save_ds(o, f(Xtr), d["y_train"], f(Xte), d["y_test"], derive(d, f"scale {how} (fit on train)"))


def ds_pca(inp, opts):
    import numpy as np
    from sklearn.decomposition import PCA
    d = load_ds(inp); k = num(opts, "-k", int) or 50
    Xtr = d["X_train"].reshape(len(d["X_train"]), -1).astype(np.float32)
    Xte = d["X_test"].reshape(len(d["X_test"]), -1).astype(np.float32)
    if d["meta"].get("image") and d["X_train"].dtype == np.uint8:
        Xtr, Xte = Xtr / 255, Xte / 255
    k = min(k, Xtr.shape[1], len(Xtr))
    p = PCA(k, random_state=0).fit(Xtr)
    m = derive(d, f"pca k={k} ({p.explained_variance_ratio_.sum():.1%} variance)"); m["image"] = False
    log(f"pca: {Xtr.shape[1]} -> {k} dims, {p.explained_variance_ratio_.sum():.1%} of variance kept")
    o = out_path(inp, opts, f"_pca{k}.npz")
    return save_ds(o, p.transform(Xtr).astype(np.float32), d["y_train"], p.transform(Xte).astype(np.float32), d["y_test"], m)


def plt_():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def save_fig(fig, o):
    def w(t):
        fig.savefig(t, dpi=130, bbox_inches="tight", format=Path(o).suffix.lstrip(".") or "png")
    atomic(Path(o), w)
    return o


def ds_preview(inp, opts):
    import numpy as np
    plt = plt_(); d = load_ds(inp); m = d["meta"]; X, y = d["X_train"], d["y_train"]
    cl = m.get("classes") or []
    if m.get("image") and X.ndim >= 3:
        n = min(64, len(X)); s = int(np.ceil(np.sqrt(n)))
        fig, ax = plt.subplots(s, s, figsize=(s * 1.2, s * 1.35))
        for i, a in enumerate(np.ravel(ax)):
            a.axis("off")
            if i < n:
                a.imshow(X[i], cmap="gray" if X.ndim == 3 else None)
                lab = int(y[i]) if m["task"] == "classification" else y[i]
                a.set_title(cl[lab] if cl and m["task"] == "classification" else str(lab), fontsize=7)
    else:
        Xf = X.reshape(len(X), -1)
        if Xf.shape[1] > 2:
            from sklearn.decomposition import PCA
            Xf = PCA(2, random_state=0).fit_transform(Xf)
        fig, a = plt.subplots(figsize=(6, 5))
        sc = a.scatter(Xf[:, 0], Xf[:, 1] if Xf.shape[1] > 1 else np.zeros(len(Xf)), c=y, s=6, cmap="tab10" if m["task"] == "classification" else "viridis")
        a.set_title(f"{m.get('name')} (first two {'PCA components' if X.reshape(len(X), -1).shape[1] > 2 else 'features'})")
        fig.colorbar(sc, ax=a)
    return save_fig(fig, out_path(inp, opts, "_preview.png"))


def ds_to_csv(inp, opts):
    import pandas as pd
    d = load_ds(inp); split = opts["-s"]
    X, y = d[f"X_{split}"], d[f"y_{split}"]
    df = pd.DataFrame(X.reshape(len(X), -1))
    feats = d["meta"].get("features") or []
    df.columns = feats if len(feats) == df.shape[1] else [f"f{i}" for i in range(df.shape[1])]
    df["label"] = y
    o = out_path(inp, opts, f"_{split}.csv")
    return atomic(o, lambda t: df.to_csv(t, index=False))


def csv_to_ds(inp, opts):
    import numpy as np, pandas as pd
    from sklearn.model_selection import train_test_split
    need_file(inp, "csv")
    df = pd.read_csv(inp)
    tgt = opts["-t"] or df.columns[-1]
    if tgt not in df.columns:
        die(f"no column {tgt}; columns: {', '.join(map(str, df.columns))}")
    y = df.pop(tgt)
    cls = (not pd.api.types.is_numeric_dtype(y)) or (pd.api.types.is_integer_dtype(y) and y.nunique() <= 20)
    X = pd.get_dummies(df, dummy_na=False).astype(np.float32)
    X = X.fillna(X.mean())
    meta = dict(name=Path(inp).stem, history=[f"from csv target={tgt}"], image=False,
                task="classification" if cls else "regression", features=list(map(str, X.columns)))
    if cls:
        codes, uniq = pd.factorize(y, sort=True); y = codes.astype("int64"); meta["classes"] = [str(u) for u in uniq]
    else:
        y = y.to_numpy(np.float32); meta["classes"] = None
    frac, seed = num(opts, "-f") or 0.2, num(opts, "-s", int) or 0
    Xtr, Xte, ytr, yte = train_test_split(X.to_numpy(), y, test_size=frac, random_state=seed,
                                          stratify=y if cls and np.bincount(y).min() >= 2 else None)
    log(f"{meta['task']}: {X.shape[1]} features, {len(Xtr)} train / {len(Xte)} test")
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
        return X.reshape(len(X), -1)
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
    model["arch"] = arch
    model["state"] = {k: v.detach().cpu().numpy() for k, v in m.state_dict().items()}   # plain arrays


def train(inp, opts):
    import numpy as np
    d = load_ds(inp); meta = d["meta"]; algo = opts["-a"]
    seed, epochs, k = num(opts, "-s", int) or 0, num(opts, "-e", int) or 5, num(opts, "-k", int) or 5
    cls = meta["task"] == "classification"
    if algo == "cnn" and not (meta.get("image") and d["X_train"].ndim >= 3 and cls):
        die("cnn needs an image classification dataset (try mlp, or skip ds-pca)")
    model = {"fk": "model", "algo": algo, "task": meta["task"], "classes": meta.get("classes"),
             "dataset": str(Path(inp).resolve()),
             "scale255": d["X_train"].dtype == np.uint8}
    X = prep(d["X_train"], model, flat=algo != "cnn"); y = d["y_train"]
    if cls and not model["classes"]:
        model["classes"] = [str(i) for i in range(int(y.max()) + 1)]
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
    log(f"trained in {model['train_seconds']}s")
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


def evaluate(inp, opts):
    import numpy as np
    from sklearn import metrics as M
    model = load_model(inp); dp, d = eval_data(model, opts)
    yp, _ = predict_arrays(model, d["X_test"]); y = d["y_test"]
    r = {"fk": "metrics", "model": str(Path(inp).resolve()), "dataset": str(Path(dp).resolve()),
         "dataset_name": d["meta"].get("name"), "history": d["meta"].get("history", []), "algo": model["algo"],
         "task": model["task"], "n_test": int(len(y)), "train_seconds": model.get("train_seconds")}
    if model["task"] == "classification":
        r.update(accuracy=round(float(M.accuracy_score(y, yp)), 4),
                 macro_f1=round(float(M.f1_score(y, yp, average="macro")), 4),
                 classes=model["classes"],
                 confusion=M.confusion_matrix(y, yp, labels=list(range(len(model["classes"])))).tolist())
        log(f"{model['algo']} on {r['dataset_name']}: accuracy {r['accuracy']:.4f}, macro-F1 {r['macro_f1']:.4f}")
    else:
        r.update(rmse=round(float(np.sqrt(M.mean_squared_error(y, yp))), 4),
                 mae=round(float(M.mean_absolute_error(y, yp)), 4), r2=round(float(M.r2_score(y, yp)), 4))
        log(f"{model['algo']} on {r['dataset_name']}: RMSE {r['rmse']}, R² {r['r2']}")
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


def plot_confusion(inp, opts):
    import numpy as np
    need_file(inp, "metrics file")
    r = json.loads(Path(inp).read_text())
    if r.get("fk") != "metrics" or "confusion" not in r:
        die("needs classification metrics from `fk evaluate`")
    plt = plt_(); c = np.array(r["confusion"]); cl = r["classes"]; n = len(cl)
    fig, a = plt.subplots(figsize=(max(5, n * 0.55), max(4.5, n * 0.5)))
    a.imshow(c, cmap="Blues")
    a.set_xticks(range(n), cl, rotation=45, ha="right", fontsize=8); a.set_yticks(range(n), cl, fontsize=8)
    a.set_xlabel("predicted"); a.set_ylabel("true")
    a.set_title(f"{r['algo']} on {r['dataset_name']}: accuracy {r['accuracy']:.3f}")
    if n <= 15:
        for i in range(n):
            for j in range(n):
                a.text(j, i, c[i, j], ha="center", va="center", fontsize=7, color="white" if c[i, j] > c.max() / 2 else "black")
    run = Path(inp).name.removesuffix(".json").removesuffix(".metrics")      # x.linear.metrics.json -> x.linear
    return save_fig(fig, out_path(Path(inp).with_name(run + ".json"), opts, "_confusion.png"))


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
                     "rmse": r.get("rmse"), "r2": r.get("r2"), "n_test": r["n_test"],
                     "train_s": r.get("train_seconds"), "file": str(p.relative_to(inp))})
    if not rows:
        die(f"no *.metrics.json under {inp} (run fk evaluate first)")
    df = pd.DataFrame(rows).dropna(axis=1, how="all")
    df = df.sort_values([c for c in ("dataset", "accuracy", "r2") if c in df], ascending=[True] + [False] * (len([c for c in ("accuracy", "r2") if c in df])))
    log(df.drop(columns="file").to_string(index=False))
    o = Path(opts["-o"]).expanduser() if opts.get("-o") else Path(inp) / "leaderboard.csv"
    return atomic(o, lambda t: df.to_csv(t, index=False))


# ---- tables -------------------------------------------------------------------------------
def csv_stats(inp, opts):
    import pandas as pd
    need_file(inp, "csv")
    df = pd.read_csv(inp)
    cols = {}
    for c in df.columns:
        s = df[c]; e = {"dtype": str(s.dtype), "missing": int(s.isna().sum()), "unique": int(s.nunique())}
        if pd.api.types.is_numeric_dtype(s):
            e.update({k: (round(float(v), 4) if pd.notna(v) else None) for k, v in s.describe()[["mean", "std", "min", "50%", "max"]].items()})
        else:
            e["top"] = {str(k): int(v) for k, v in s.value_counts().head(5).items()}
        cols[str(c)] = e
    return json.dumps({"rows": len(df), "columns": len(df.columns), "per_column": cols}, indent=2)


def csv_plot(inp, opts):
    import numpy as np, pandas as pd
    need_file(inp, "csv")
    plt = plt_(); df = pd.read_csv(inp); kind, x, y = opts["-k"], opts["-x"], opts["-y"]
    for c in (x, y):
        if c and c not in df.columns:
            die(f"no column {c}; columns: {', '.join(map(str, df.columns))}")
    numc = df.select_dtypes("number").columns
    if kind == "hist" and not x:
        cols = list(numc[:16]); n = len(cols); s = int(np.ceil(np.sqrt(n))) or 1
        fig, ax = plt.subplots(s, s, figsize=(s * 3, s * 2.4))
        for a, c in zip(np.ravel(ax), cols):
            a.hist(df[c].dropna(), bins=30); a.set_title(str(c), fontsize=8)
        for a in np.ravel(ax)[n:]:
            a.axis("off")
    else:
        x = x or (numc[0] if len(numc) else df.columns[0]); fig, a = plt.subplots(figsize=(7, 4.5))
        if kind == "hist":
            a.hist(df[x].dropna(), bins=40); a.set_xlabel(x)
        elif kind == "bar":
            v = df[x].value_counts().head(30) if not y else df.groupby(x)[y].mean().head(30)
            v.plot.bar(ax=a); a.set_ylabel(y or "count")
        else:
            y = y or next((c for c in numc if c != x), None)
            if y is None:
                die("needs a numeric y column (-y)")
            (a.plot if kind == "line" else a.scatter)(df[x], df[y], **({} if kind == "line" else {"s": 6}))
            a.set_xlabel(x); a.set_ylabel(y)
    return save_fig(fig, out_path(inp, opts, f"_{kind}.png"))


# ---- orderings ----------------------------------------------------------------------------
def shuffle_score(inp, opts):
    from scipy.stats import kendalltau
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
def run(tool, argv):
    return cli.run(tool, argv, globals())


if __name__ == "__main__":
    cli.main(globals())
