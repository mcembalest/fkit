#!/usr/bin/env python3
"""Play a shuffled chunk run in a proposed order.

A submission is a list of predicted original positions, one per shuffled file
(submission[i] is where shuf_i is placed). The video shows the chunks in that
order. The audio is lifted by the same permutation: under each chunk plays the
source slice that truly belongs to it, so a correct submission sounds like the
original. Each slice gets the same 3 ms fades as the
shuffled video. The run's own files are not touched.

usage: submission_render.py run.json submission.json [out.mp4]
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True                                   # keep lib/ free of __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -I leaves the script folder off sys.path
import shuffle_render as sr


def main(json_path, sub_path, out):
    json_path, sub_path = os.path.abspath(json_path), os.path.abspath(sub_path)
    with open(json_path, encoding="utf-8") as fh:
        g = json.load(fh)
    with open(sub_path, encoding="utf-8") as fh:
        sub = json.load(fh)
    if isinstance(sub, dict):
        sub = sub.get("submission") or sub.get("permutation")
    root = os.path.dirname(json_path)
    perm, chunk, fps, mode, src = g["permutation"], float(g["chunk_seconds"]), g["fps"], g["mode"], g["source"]
    n = len(perm)
    if not isinstance(sub, list) or sorted(sub) != list(range(n)):
        sys.exit("error: submission is not a permutation of 0..%d" % (n - 1))
    if not os.path.exists(src):          # folders renamed since: look next to the JSON
        nearby = os.path.join(root, os.path.basename(src))
        if os.path.exists(nearby):
            src = nearby
    out = os.path.abspath(out) if out else os.path.splitext(sub_path)[0] + ".mp4"
    if os.path.exists(out):
        sys.exit("error: output already exists: " + out)
    folder = os.path.join(root, g["chunks_folder"])
    ext = "png" if mode == "frame" else "mp4"
    shuf_files = [os.path.join(folder, f"shuf_{i:05d}.{ext}") for i in range(n)]
    missing = [f for f in shuf_files if not os.path.exists(f)]
    if missing:
        sys.exit(f"error: {len(missing)} chunk files missing, e.g. {missing[0]}")
    at = [0] * n                         # submitted position p -> shuffled file index
    for i, p in enumerate(sub):
        at[p] = i
    files = [shuf_files[i] for i in at]
    true_slices = [perm[i] for i in at]  # the source slice that belongs to each shown chunk

    tmp_out = out + ".tmp.mp4"
    with tempfile.TemporaryDirectory(prefix="fk_submission_") as tmp:
        if mode == "frame":
            wav = None
            if os.path.exists(src) and sr.probe(src, "a", "stream=index"):
                print("rebuilding audio from the source track…", flush=True)
                rate, ch, data = sr.read_source_audio(src, tmp)
                wav = os.path.join(tmp, "submission.wav")
                sr.write_wav(wav, rate, ch, sr.build_audio(rate, ch, data, true_slices, chunk, fade=True))
            else:
                print(f"warning: no source audio, rendering silent: {src}", flush=True)
            print(f"rendering {os.path.basename(out)}…", flush=True)
            sr.render_stills(files, chunk, fps, wav, tmp_out, tmp, "p")
        else:
            print(f"rendering {os.path.basename(out)}…", flush=True)
            sr.render_clips(files, fps, tmp_out, tmp, "p")
    os.replace(tmp_out, out)
    print("output:", out)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: submission_render.py run.json submission.json [out.mp4]")
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else "")
