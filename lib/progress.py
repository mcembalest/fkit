"""One progress bar for every fk function, drawn on stderr.

    from progress import Bar
    with Bar(total_bytes, "mnist.npz", unit="B") as bar:
        bar.update(n)                        # add n done

    python3 progress.py watch FILE PID [TOTAL_BYTES] [LABEL]   # bash: bar for a file another process writes

A terminal gets a coloured bar redrawn ~15 times a second; anything else (an agent's shell,
a pipe, a log file) gets nothing, since the function's own summary line says what happened.
Unknown totals get a spinner.
Python 3.9-compatible: macOS's system python3 runs the `watch` form.
"""
import os, sys, time

WIDTH = 28
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def human(n, unit):
    if unit != "B":
        return f"{n:,.0f}"
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1000


def clock(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class Bar:
    def __init__(self, total=None, label="", unit="", stream=sys.stderr):
        self.total, self.label, self.unit, self.out = total or None, label, unit, stream
        self.tty = stream.isatty() and os.environ.get("TERM") != "dumb"
        self.every = 1 / 15
        self.n, self.t0, self.last, self.rate, self.suffix, self.tick = 0, time.time(), 0.0, 0.0, "", 0
        self._mark = (self.t0, 0)

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        self.close(ok=kind is None)

    def update(self, n=1, suffix=None):
        self.n += n
        if suffix is not None:
            self.suffix = suffix
        now = time.time()
        if now - self.last >= self.every:
            self._draw(now)

    def set(self, done, suffix=None):
        self.update(done - self.n, suffix)

    def _speed(self, now):
        t, n = self._mark
        if now - t >= 0.5:                      # smooth the rate over half-second windows
            inst = (self.n - n) / (now - t)
            self.rate = inst if not self.rate else 0.7 * self.rate + 0.3 * inst
            self._mark = (now, self.n)
        return self.rate

    def _line(self, now):
        rate = self._speed(now)
        dim, bold, reset = ("\033[2m", "\033[1m", "\033[0m") if self.tty else ("", "", "")
        per = "" if rate <= 0 else f"{human(rate, self.unit)}/s" if self.unit == "B" else f"{rate:,.1f}/s"
        if self.total:
            f = min(self.n / self.total, 1.0)
            full = int(f * WIDTH)
            half = "╸" if f * WIDTH - full >= 0.5 and full < WIDTH else ""
            bar = f"{bold}{'━' * full}{half}{reset}{dim}{'━' * (WIDTH - full - len(half))}{reset}"
            eta = f"{clock((self.total - self.n) / rate)} left" if rate > 0 and self.n < self.total else ""
            parts = [bar, f"{f:4.0%}", f"{human(self.n, self.unit)}/{human(self.total, self.unit)}", per, eta]
        else:
            self.tick += 1
            parts = [SPIN[self.tick % len(SPIN)], human(self.n, self.unit), per, clock(now - self.t0)]
        return "  ".join(p for p in [self.label] + parts + [self.suffix] if p)

    def _draw(self, now):
        self.last = now
        if not self.tty:
            return
        self.out.write("\r" + self._line(now) + ("\033[K" if self.tty else ""))
        self.out.flush()

    def close(self, ok=True):
        if not self.tty:
            return
        if ok is None and not self.n:           # nothing happened: leave no line behind
            self.out.write("\r\033[K" if self.tty else "")
            self.out.flush()
            return
        took = time.time() - self.t0
        green, reset = ("\033[32m", "\033[0m") if self.tty else ("", "")
        mark = f"{green}✓{reset}" if ok else "•" if ok is None else "✗"
        avg = f"  ({human(self.n / took, self.unit)}/s)" if self.unit == "B" and took > 0 else ""
        tail = f"  {self.suffix}" if self.suffix else ""
        self.out.write(f"\r{mark} {self.label}  {human(self.n, self.unit)} in {clock(took)}{avg}{tail}"
                       + ("\033[K" if self.tty else "") + "\n")
        self.out.flush()


def watch(path, pid, total=None, label=""):
    """Draw a bar for a file another process is writing, until that process exits."""
    def alive():
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    bar = Bar(total, label or os.path.basename(path), unit="B")
    while alive():
        try:
            bar.set(os.path.getsize(path))
        except OSError:
            pass
        time.sleep(0.1)
    try:
        bar.n = os.path.getsize(path)
    except OSError:
        pass
    bar.close(ok=True if total and bar.n >= total else None)    # the writer reports its own failure


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 3 or a[0] != "watch":
        sys.exit("usage: progress.py watch FILE PID [TOTAL_BYTES] [LABEL]")
    watch(a[1], int(a[2]), int(a[3]) if len(a) > 3 and a[3].isdigit() and int(a[3]) > 0 else None,
          a[4] if len(a) > 4 else "")
