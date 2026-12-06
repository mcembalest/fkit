#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow>=10"]
# ///
"""FKit's media functions: videos made from pictures and words. Pillow, macOS `say`, ffmpeg.

Called as `media.py <function-script> args...` by functions/*.sh (see data.py for the convention).
"""
import json, re, shutil, subprocess, sys, tempfile, textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cli
from cli import die, log, num, out_path, atomic, need_file

W, H = 1920, 1080
FONTS = ["/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc", "/Library/Fonts/Arial Unicode.ttf"]


def font(size):
    from PIL import ImageFont
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def wrap(draw, text, f, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur); cur = w
    return lines + ([cur] if cur else [])


def slide(image, words, dest):
    """A 1920x1080 frame: the picture, with the words as a caption under it; no picture, the words alone."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(im)
    if image:
        cap = font(40); lines = wrap(d, words, cap, W - 240)[:3]
        band = 60 + 56 * len(lines)
        pic = Image.open(image).convert("RGB")
        s = min((W - 160) / pic.width, (H - band - 80) / pic.height)
        pic = pic.resize((int(pic.width * s), int(pic.height * s)), Image.LANCZOS)
        im.paste(pic, ((W - pic.width) // 2, 40 + (H - band - 80 - pic.height) // 2))
        y = H - band + 20
        for ln in lines:
            d.text(((W - d.textlength(ln, font=cap)) / 2, y), ln, font=cap, fill="#333333"); y += 56
    else:
        big = font(72); lines = wrap(d, words, big, W - 360)
        y = (H - 96 * len(lines)) / 2
        for ln in lines:
            d.text(((W - d.textlength(ln, font=big)) / 2, y), ln, font=big, fill="#111111"); y += 96
    im.save(dest)


def narrate(inp, opts):
    """A script of lines `picture.png | words` (or `| words` for words alone) as a narrated video."""
    need_file(inp, "file")
    for tool in ("say", "ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die(f"narrate needs {tool}")
    base = Path(inp).resolve().parent
    parts = []
    for n, line in enumerate(Path(inp).read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "|" not in line:
            die(f"line {n}: expected 'picture | words' or '| words'")
        pic, words = (x.strip() for x in line.split("|", 1))
        p = (base / pic) if pic and not Path(pic).is_absolute() else Path(pic) if pic else None
        if p and not p.is_file():
            die(f"line {n}: no picture {p}")
        if not words:
            die(f"line {n}: no words to say")
        parts.append((p, words))
    if not parts:
        die(f"nothing to narrate in {inp}")
    voice = ["-v", opts["-v"]] if opts.get("-v") else []
    rate = str(num(opts, "-r", int) or 180)
    o = out_path(inp, opts, ".mp4")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp); segs = []
        for i, (p, words) in enumerate(parts):
            if sys.stderr.isatty():
                log(f"slide {i + 1}/{len(parts)}: {words[:70]}")
            slide(p, words, tmp / f"{i}.png")
            subprocess.run(["say", *voice, "-r", rate, "-o", str(tmp / f"{i}.aiff"), words], check=True)
            dur = float(subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0",
                                        str(tmp / f"{i}.aiff")], capture_output=True, text=True).stdout.strip() or 3) + 0.7
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-i", str(tmp / f"{i}.png"),
                            "-i", str(tmp / f"{i}.aiff"), "-af", "apad", "-t", f"{dur:.2f}", "-c:v", "libx264",
                            "-tune", "stillimage", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100",
                            str(tmp / f"{i}.mp4")], check=True)
            segs.append(tmp / f"{i}.mp4")
        (tmp / "list.txt").write_text("".join(f"file '{s}'\n" for s in segs))
        def w(t):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"),
                            "-c", "copy", "-f", "mp4", str(t)], check=True)
        atomic(o, w)
    total = float(subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", str(o)],
                                 capture_output=True, text=True).stdout.strip() or 0)
    log(f"{len(parts)} slides, {total:.0f} s")
    return o


if __name__ == "__main__":
    cli.main(globals())
