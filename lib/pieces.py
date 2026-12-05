#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""FKit's order tools: chunk and shuffle anything ordered. Standard library only (ffmpeg for video).

The order of a thing is its pieces: a video's spans of time, a CSV's rows, a file's lines, a
chunks folder's files. chunk cuts the pieces out; shuffle scrambles them and keeps the type.
Both write what they did beside their output as <output>.json, so the order can be restored
or scored (shuffle's "permutation": permutation[i] is the original position of piece i).
"""
import csv, io, json, os, random, secrets, shutil, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cli
from cli import die, log, num, atomic

VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
FIXED_TIME = time.mktime((2000, 1, 1, 0, 0, 0, 0, 0, -1))   # every shuffled piece gets this date


def kind(p: Path):
    if p.is_dir():
        return "chunks"
    if not p.is_file():
        die(f"no such file or folder: {p}")
    s = p.suffix.lower()
    return "video" if s in VIDEO else "csv" if s in (".csv", ".tsv") else "lines"


def sidecar(out: Path, folder=False) -> Path:
    j = out.with_name(out.name + ".json") if folder else out.with_suffix(".json")
    if j == out:
        die(f"{out} is JSON, so its order record would overwrite it: pass -o with another extension")
    return j


def fresh(p: Path):
    if p.exists():
        die(f"already exists: {p}")
    return p


def write_json(p: Path, obj):
    atomic(p, lambda t: t.write_text(json.dumps(obj, indent=2) + "\n"))


def probe(p, entry, stream=None):
    cmd = ["ffprobe", "-v", "error"] + (["-select_streams", stream] if stream else []) + \
          ["-show_entries", entry, "-of", "csv=p=0", str(p)]
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


def video_info(p):
    dur = float(probe(p, "format=duration") or 0)
    fps = probe(p, "stream=avg_frame_rate", "v:0")
    return dur, (fps if fps not in ("", "0/0") else "30"), bool(probe(p, "stream=index", "a"))


def ffmpeg(*args):
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", *map(str, args)])
    if r.returncode:
        die("ffmpeg failed")


def table(p: Path):
    text = p.read_text()
    dialect = csv.excel_tab if p.suffix.lower() == ".tsv" else csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    return rows[:1], rows[1:], dialect


def put_table(p: Path, rows, dialect):
    def w(t):
        with open(t, "w", newline="") as f:
            csv.writer(f, dialect).writerows(rows)
    atomic(p, w)


# ---- chunk -------------------------------------------------------------------------------
def chunk(inp, opts):
    src, k = Path(inp).expanduser(), kind(Path(inp).expanduser())
    if k == "chunks":
        die("already a folder of chunks")
    every = num(opts, "-n") or (1 if k == "video" else 1000)
    out = Path(opts["-o"]).expanduser() if opts.get("-o") else src.with_name(src.stem + "_chunks")
    meta = {"source": str(src.resolve()), "kind": k, "every": every}
    fresh(sidecar(out, True)); out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        die(f"output folder is not empty: {out}")
    if k == "video":
        dur, fps, _ = video_info(src)
        mode = opts["-m"]
        meta |= {"mode": mode, "chunk_seconds": every, "fps": fps, "source_duration_seconds": dur}
        if mode == "clip":
            # Each chunk is cut from its exact span and encoded on its own, so every chunk starts at
            # time 0 with the same length and encoder state: nothing in a chunk tells where it came
            # from. Whole chunks only (a short last one would stand out). Even sides, as H.264 needs.
            n = int(dur / every + 1e-6)
            if n < 1:
                die(f"the video is shorter than one chunk ({every} s)")
            log(f"cutting {n} chunks of {every} s…")
            for i in range(n):
                ffmpeg("-ss", f"{i * every:.6f}", "-i", src, "-t", every, "-map", "0:v:0", "-map", "0:a?",
                       "-map_metadata", "-1", "-vf", f"fps={fps}:start_time=0,scale=trunc(iw/2)*2:trunc(ih/2)*2",
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac",
                       out / f"chunk_{i:05d}.mp4")
        else:                                                     # one frame from the start of each chunk
            ffmpeg("-i", src, "-vf", f"fps=1/{every}", "-start_number", "0", out / "chunk_%05d.png")
    elif k == "csv":
        head, rows, dialect = table(src)
        every = int(every)
        for i in range(0, max(len(rows), 1), every):
            put_table(out / f"chunk_{i // every:05d}{src.suffix}", head + rows[i:i + every], dialect)
    else:
        lines, every = src.read_text().splitlines(keepends=True), int(every)
        for i in range(0, max(len(lines), 1), every):
            atomic(out / f"chunk_{i // every:05d}{src.suffix}", lambda t: t.write_text("".join(lines[i:i + every])))
    meta["pieces"] = sorted(f.name for f in out.iterdir() if f.name.startswith("chunk_"))
    if not meta["pieces"]:
        die("no chunks written")
    write_json(sidecar(out, True), meta)
    log(f"{len(meta['pieces'])} chunks in {out}")
    return out


# ---- shuffle -----------------------------------------------------------------------------
def shuffle(inp, opts):
    src = Path(inp).expanduser().resolve()
    k = kind(src)
    seed = opts.get("-s") or str(secrets.randbelow(10**9))
    rng = random.Random(seed)
    if opts.get("-o"):
        out = Path(opts["-o"]).expanduser()
    else:
        out = src.with_name(src.stem + "_shuffled" + ("" if k == "chunks" else src.suffix))
    if out.resolve() == src:
        die(f"refusing to overwrite the input: {out}")
    folder = k == "chunks"
    fresh(out); fresh(sidecar(out, folder))
    order = {"source": str(src), "kind": k, "seed": seed,
             "permutation_meaning": "permutation[i] is the original 0-based position of piece i; sorting by it restores the order"}

    if k == "chunks":
        meta = json.loads(sidecar(src, True).read_text()) if sidecar(src, True).exists() else {}
        pieces = meta.get("pieces") or sorted(f.name for f in src.iterdir() if f.is_file() and not f.name.startswith("."))
        if not pieces:
            die(f"no pieces in {src}")
        n = len(pieces); perm = list(range(n)); rng.shuffle(perm)
        ext = Path(pieces[0]).suffix
        # Copy in shuffled order to new files with one fixed date: names, inodes and file times
        # carry no trace of the true order. Hand a solver only the shuf_* files.
        tmp = out.with_name(f".{out.name}.tmp{os.getpid()}"); tmp.mkdir(parents=True)
        for i, o in enumerate(perm):
            shutil.copyfile(src / pieces[o], tmp / f"shuf_{i:05d}{ext}")
        for f in tmp.iterdir():
            os.utime(f, (FIXED_TIME, FIXED_TIME))
        os.replace(tmp, out)
        d, video = meta.get("chunk_seconds"), meta.get("kind") == "video"
        base = Path(meta.get("source", src)).stem
        # the shape frame-shuffle runs have, so shuffle-score, shuffle-render and submission-render take it
        order |= {k2: meta[k2] for k2 in ("mode", "chunk_seconds", "fps", "source_duration_seconds") if k2 in meta}
        order |= {"source": meta.get("source", str(src)), "num_chunks": n, "permutation": perm,
                  "chunks_folder": out.name, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                  "chunks": [{"file": f"shuf_{i:05d}{ext}", "original_index": o,
                              **({"start_seconds": o * d, "end_seconds": (o + 1) * d} if video and d else {})}
                             for i, o in enumerate(perm)]}
        if video:
            order |= {"shuffled_video": f"{out.name}/{base}_shuffled.mp4", "ordered_video": f"{out.name}_ordered.mp4"}
    elif k == "video":
        every = num(opts, "-n") or 1
        dur, _, audio = video_info(src)
        n = int(dur / every + 1e-6)
        if n < 1:
            die(f"the video is shorter than one piece ({every} s)")
        perm = list(range(n)); rng.shuffle(perm)
        parts, labels = [], []
        for i, o in enumerate(perm):
            a, b = o * every, (o + 1) * every
            parts.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}]")
            if audio:
                parts.append(f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]")
            labels.append(f"[v{i}]" + (f"[a{i}]" if audio else ""))
        graph = ";".join(parts) + f";{''.join(labels)}concat=n={n}:v=1:a={int(audio)}[v]" + ("[a]" if audio else "")
        log(f"shuffling {n} pieces of {every} s…")
        atomic(out, lambda t: ffmpeg("-i", src, "-filter_complex", graph, "-map", "[v]", *(["-map", "[a]"] if audio else []),
                                      "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", t))
        order |= {"piece_seconds": every, "permutation": perm}
    elif k == "csv":
        head, rows, dialect = table(src)
        perm = list(range(len(rows))); rng.shuffle(perm)
        put_table(out, head + [rows[o] for o in perm], dialect)
        order["permutation"] = perm
    else:
        lines = src.read_text().splitlines(keepends=True)
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        perm = list(range(len(lines))); rng.shuffle(perm)
        atomic(out, lambda t: t.write_text("".join(lines[o] for o in perm)))
        order["permutation"] = perm
    write_json(sidecar(out, folder), order)
    log(f"order: {sidecar(out, folder)}")
    return out


if __name__ == "__main__":
    cli.main(globals())
