#!/usr/bin/env python3
"""Render the videos for a shuffled chunk run from its JSON, reusing the existing
chunks and permutation (nothing is reshuffled):

  <chunks folder>/<video>_shuffled.mp4  chunks in shuffled order, with the source
                                        audio rearranged by the same permutation
  <json folder>/<folder>_ordered.mp4    chunks in their true order, with the
                                        source audio underneath

Frame mode: the audio is rebuilt from the source track, cut into the same slices
as the frames (slot k = [k*chunk, (k+1)*chunk) seconds), sample-exact. Each
shuffled slice gets a 3 ms fade at both ends so the cuts don't click.
Clip mode: the chunks already carry their own audio and are joined as-is.

usage: shuffle_render.py run.json
"""
import array
import json
import os
import subprocess
import sys
import tempfile
import wave

FADE_SECONDS = 0.003


def run(cmd):
    subprocess.run(cmd, check=True)


def probe(path, select, entries):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", select, "-show_entries", entries,
         "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()
    return out.split("\n")[0].strip(",") if out else ""


def even_scale():
    return "scale=trunc(iw/2)*2:trunc(ih/2)*2"


# ---- audio (frame mode) -----------------------------------------------------
def read_source_audio(src, tmp):
    """Decode the source's audio to 16-bit PCM, padded so sample 0 is t=0."""
    wav_path = os.path.join(tmp, "source.wav")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-vn",
         "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le", wav_path])
    with wave.open(wav_path, "rb") as w:
        rate, channels = w.getframerate(), w.getnchannels()
        data = array.array("h", w.readframes(w.getnframes()))
    return rate, channels, data


def build_audio(rate, channels, data, order, chunk, fade):
    """Concatenate source slices in `order` (slot k = [k*chunk, (k+1)*chunk))."""
    bound = lambda k: round(k * chunk * rate)
    fade_n = int(FADE_SECONDS * rate) if fade else 0
    out = array.array("h")
    for k in order:
        start, end = bound(k), bound(k + 1)
        seg = data[start * channels:end * channels]
        missing = (end - start) * channels - len(seg)
        if missing > 0:                       # source audio a little shorter than video
            seg.extend([0] * missing)
        frames = len(seg) // channels
        for j in range(min(fade_n, frames // 2)):
            g = j / fade_n
            for c in range(channels):
                seg[j * channels + c] = int(seg[j * channels + c] * g)
                seg[(frames - 1 - j) * channels + c] = int(seg[(frames - 1 - j) * channels + c] * g)
        out.extend(seg)
    return out


def write_wav(path, rate, channels, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())


# ---- video ------------------------------------------------------------------
def render_stills(files, chunk, fps, wav, out, tmp, tag):
    """Hold each still for one chunk; output at the source frame rate."""
    seq = os.path.join(tmp, "seq_" + tag)
    os.mkdir(seq)
    for i, f in enumerate(files):
        os.symlink(f, os.path.join(seq, f"{i:05d}.png"))
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y",
           "-framerate", f"1/{chunk}", "-start_number", "0", "-i", os.path.join(seq, "%05d.png")]
    if wav:
        cmd += ["-i", wav]
    # round=up: each output frame shows the most recent still, not the nearest one
    cmd += ["-vf", f"fps={fps}:round=up,{even_scale()}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    if wav:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    run(cmd + [out])


def render_clips(files, fps, out, tmp, tag):
    """Join clips in order. Video frames are renumbered consecutively (exact order);
    each clip's audio is placed where its video starts (no drift across clips)."""
    lst = os.path.join(tmp, f"concat_{tag}.txt")
    with open(lst, "w") as fh:
        for f in files:
            d = probe(f, "v:0", "stream=duration")
            fh.write("file '%s'\nduration %s\n" % (f.replace("'", "'\\''"), d))
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y",
           "-f", "concat", "-safe", "0", "-i", lst,
           "-vf", f"setpts=N/({fps})/TB", "-r", fps,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    if probe(files[0], "a", "stream=index"):
        cmd += ["-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-b:a", "192k"]
    run(cmd + [out])


# ---- JSON (the run layout: permutation on one line) ------------------------
def dump_json(g, path):
    lines = []
    for k, v in g.items():
        if k == "chunks":
            body = ",\n".join("    " + json.dumps(c, ensure_ascii=False) for c in v)
            lines.append('  "chunks": [\n' + body + "\n  ]")
        else:
            lines.append("  %s: %s" % (json.dumps(k), json.dumps(v, ensure_ascii=False)))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("{\n" + ",\n".join(lines) + "\n}\n")
    os.replace(tmp, path)


def main(json_path):
    json_path = os.path.abspath(json_path)
    with open(json_path, encoding="utf-8") as fh:
        g = json.load(fh)
    root = os.path.dirname(json_path)
    perm, chunk, fps, mode, src = g["permutation"], float(g["chunk_seconds"]), g["fps"], g["mode"], g["source"]
    n = len(perm)
    if not os.path.exists(src):          # folders renamed since: look next to the JSON
        nearby = os.path.join(root, os.path.basename(src))
        if os.path.exists(nearby):
            src = nearby
    if sorted(perm) != list(range(n)):
        sys.exit("error: permutation is not a permutation of 0..%d" % (n - 1))
    folder = os.path.join(root, g["chunks_folder"])
    ext = "png" if mode == "frame" else "mp4"
    base = os.path.splitext(os.path.basename(src))[0]
    shuffled_rel = g.get("shuffled_video") or f'{g["chunks_folder"]}/{base}_shuffled.mp4'
    ordered_rel = g.get("ordered_video") or f'{g["chunks_folder"]}_ordered.mp4'
    shuffled, ordered = os.path.join(root, shuffled_rel), os.path.join(root, ordered_rel)

    shuf_files = [os.path.join(folder, f"shuf_{i:05d}.{ext}") for i in range(n)]
    missing = [f for f in shuf_files if not os.path.exists(f)]
    if missing:
        sys.exit(f"error: {len(missing)} chunk files missing, e.g. {missing[0]}")
    inv = [0] * n                       # true position k -> shuffled file index
    for i, o in enumerate(perm):
        inv[o] = i
    ordered_files = [shuf_files[inv[k]] for k in range(n)]

    with tempfile.TemporaryDirectory(prefix="fk_render_") as tmp:
        if mode == "frame":
            wav_s = wav_o = None
            if os.path.exists(src) and probe(src, "a", "stream=index"):
                print("rebuilding audio from the source track…", flush=True)
                rate, ch, data = read_source_audio(src, tmp)
                wav_s, wav_o = os.path.join(tmp, "shuffled.wav"), os.path.join(tmp, "ordered.wav")
                write_wav(wav_s, rate, ch, build_audio(rate, ch, data, perm, chunk, fade=True))
                write_wav(wav_o, rate, ch, build_audio(rate, ch, data, range(n), chunk, fade=False))
            elif not os.path.exists(src):
                print(f"warning: source not found, rendering without audio: {src}", flush=True)
            print(f"rendering {os.path.basename(shuffled)}…", flush=True)
            render_stills(shuf_files, chunk, fps, wav_s, shuffled + ".tmp.mp4", tmp, "s")
            print(f"rendering {os.path.basename(ordered)}…", flush=True)
            render_stills(ordered_files, chunk, fps, wav_o, ordered + ".tmp.mp4", tmp, "o")
        else:
            print(f"rendering {os.path.basename(shuffled)}…", flush=True)
            render_clips(shuf_files, fps, shuffled + ".tmp.mp4", tmp, "s")
            print(f"rendering {os.path.basename(ordered)}…", flush=True)
            render_clips(ordered_files, fps, ordered + ".tmp.mp4", tmp, "o")
    os.replace(shuffled + ".tmp.mp4", shuffled)
    os.replace(ordered + ".tmp.mp4", ordered)

    if g.get("shuffled_video") != shuffled_rel or g.get("ordered_video") != ordered_rel:
        new = {}
        for k, v in g.items():
            if k == "ordered_video":
                continue
            new[k] = v
            if k == "shuffled_video":
                new["ordered_video"] = ordered_rel
        new.setdefault("shuffled_video", shuffled_rel)
        new.setdefault("ordered_video", ordered_rel)
        dump_json(new, json_path)
    print("shuffled video:", shuffled)
    print("ordered video:", ordered)
    print("output:", os.path.join(root, g["chunks_folder"]))   # the run, as the chunks folder it was given


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: render run.json")
    main(sys.argv[1])
