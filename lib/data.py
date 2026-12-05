#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy>=2", "pandas>=2", "scikit-learn>=1.5", "torch>=2.5", "matplotlib>=3.9"]
# ///
"""FKit's Python tools: datasets, models, tables and plots.

Called as `data.py <tool-script> args...` by tools/*.sh. The tool's header comments are its
CLI spec (the same lines the GUI reads), so a tool's interface is written down exactly once.
The function named after the tool runs; it takes (input, opts) and returns its result:
a path (printed as `output: <path>`) or, for tools that return `text`, data on stdout.

Safety rules, applied everywhere: outputs are written atomically (temp file, then rename),
a tool never writes over its own input, downloads are parsed as data (no pickle), and
subprocesses get argument lists, never shell strings.
"""
import json, os, re, sys, time
from pathlib import Path

DATA = Path(os.environ.get("FK_DATA", Path.home() / "fkit-data"))
CACHE = Path(os.environ.get("FK_CACHE", Path.home() / ".cache" / "fkit"))


# ---- the header is the CLI ---------------------------------------------------------------
def spec(tool: Path):
    s = {"name": tool.stem, "input": "video", "returns": "", "opts": {}, "flags": {}, "desc": ""}
    for line in tool.read_text().splitlines():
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
    import numpy as np, torch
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
    import numpy as np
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


# ---- this machine: AI spend, battery, things left running ---------------------------------
def since(window):
    """Start of a window: '24h', '7d', '90m' back from now, or 'today' (local midnight)."""
    from datetime import datetime, timedelta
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


def machine_csv(name, opts, rows, cols):
    import pandas as pd
    df = pd.DataFrame(rows, columns=cols)
    o = Path(opts["-o"]).expanduser() if opts.get("-o") else DATA / "machine" / f"{name}.csv"
    o.parent.mkdir(parents=True, exist_ok=True)
    return df, atomic(o, lambda t: df.to_csv(t, index=False))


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
    from datetime import datetime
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
    df, o = machine_csv(f"ai-spend_{inp}_{by}", opts, rows, [by, "usd", "input_mtok", "output_mtok", "calls", "sessions"])
    log(df.head(25).to_string(index=False) if len(df) else "no Claude Code calls in this window")
    log(f"total ${df['usd'].sum():,.2f} over {df['calls'].sum()} calls since {start:%Y-%m-%d %H:%M} (API list prices)")
    if unpriced:
        log(f"not priced (unknown model): {', '.join(sorted(unpriced))}")
    return o


def battery_log(inp, opts):
    import subprocess
    from datetime import datetime
    start = since(inp)
    txt = subprocess.run(["pmset", "-g", "log"], capture_output=True, text=True).stdout
    pts = []
    for m in re.finditer(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4}) .*?Using (Batt|AC|BATT)[ \t]*\(Charge:[ \t]*(\d+)", txt, re.M):
        t = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S %z")
        p = (t, int(m[3]), "battery" if m[2].lower() == "batt" else "ac")
        if t >= start and (not pts or pts[-1][1:] != p[1:]):
            pts.append(p)
    now = re.search(r"'(AC|Battery) Power'.*?(\d+)%", subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout, re.S)
    if now:                                    # the log only records changes: add the live reading
        p = (datetime.now().astimezone(), int(now[2]), "ac" if now[1] == "AC" else "battery")
        if not pts or pts[-1][1:] != p[1:]:
            pts.append(p)
    if not pts:
        die("no battery readings in this window (desktop Mac, or the power log was cleared)")
    rows = [[t.strftime("%Y-%m-%d %H:%M"), round((t - pts[0][0]).total_seconds() / 3600, 3), c, s] for t, c, s in pts]
    df, o = machine_csv(f"battery_{inp}", opts, rows, ["time", "hours", "charge", "source"])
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
    return o


def left_running(inp, opts):
    import subprocess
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
    rows = []
    ps = subprocess.run(["ps", "-Ao", "pid=,etime=,time=,rss=,comm="], capture_output=True, text=True).stdout
    for line in ps.splitlines():
        pid, et, ct, rss, comm = line.split(None, 4)
        pid, up, cpu, mb = int(pid), secs(et), secs(ct), int(rss) / 1024
        system = comm.startswith(("/System/", "/usr/", "/sbin/", "/Library/Apple/")) and not re.search(r"Virtualiz|qemu", comm)
        busy = mb >= min_mb or cpu / max(up, 1) > .05
        if pid in awake or (up >= age and busy and not system):
            rows.append([pid, Path(comm).name, round(up / 3600, 1), round(mb), round(cpu / 3600, 2),
                         round(100 * cpu / max(up, 1), 1), awake.get(pid, ""), comm])
    rows.sort(key=lambda r: (not r[6], -r[3]))
    df, o = machine_csv(f"left-running_{inp}", opts, rows,
                        ["pid", "name", "up_hours", "mem_mb", "cpu_hours", "avg_cpu_pct", "keeps_awake", "path"])
    log(df.drop(columns="path").to_string(index=False) if len(df) else "nothing big or long-running, and nothing keeping the Mac awake")
    return o


# ---- main ---------------------------------------------------------------------------------
def run(tool, argv):
    """Run a tool script's function with CLI arguments; returns (spec, result)."""
    s = spec(Path(tool))
    inp, opts = parse(s, argv)
    fn = globals().get(s["name"].replace("-", "_"))
    if not callable(fn):
        die(f"no python function for tool {s['name']}")
    return s, fn(inp, opts)


def main():
    if len(sys.argv) < 2:
        die("usage: data.py <tool-script> args...")
    s, res = run(sys.argv[1], sys.argv[2:])
    print(res if s["returns"].split("/")[0] == "text" else f"output: {res}")


if __name__ == "__main__":
    main()
