#!/usr/bin/env python3
"""pomo.py - a small terminal pomodoro timer with big digits (stdlib only).

  pomo.py                  50 min focus / 10 min short break / 30 min long
                           break after every 3 short breaks
  pomo.py -w 25 -s 5 -l 15 custom lengths (minutes)
  pomo.py 10m              one-off countdown (also 90s, 1h30m, 7 = minutes)

keys: space pause/resume · s skip · r restart · +/- one minute · q quit

If PyGObject + AppIndicator3 are installed (GNOME also needs the AppIndicator
extension), the countdown also shows in the top bar, with a small menu.
"""
import argparse
import contextlib
import math
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import termios
import threading
import time
import tty

try:  # optional top-bar indicator
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("AppIndicator3", "0.1")
    from gi.repository import AppIndicator3, GLib, Gtk
except (ImportError, ValueError):
    AppIndicator3 = None

FONT = {
    "0": ["###", "#.#", "#.#", "#.#", "###"],
    "1": [".#.", "##.", ".#.", ".#.", "###"],
    "2": ["###", "..#", "###", "#..", "###"],
    "3": ["###", "..#", "###", "..#", "###"],
    "4": ["#.#", "#.#", "###", "..#", "..#"],
    "5": ["###", "#..", "###", "..#", "###"],
    "6": ["###", "#..", "###", "#.#", "###"],
    "7": ["###", "..#", "..#", "..#", "..#"],
    "8": ["###", "#.#", "###", "#.#", "###"],
    "9": ["###", "#.#", "###", "..#", "###"],
    ":": [".", "#", ".", "#", "."],
}
PHASES = {  # label, ANSI colour, tray emoji
    "focus": ("FOCUS", "31", "🍅"),
    "short": ("SHORT BREAK", "32", "☕"),
    "long": ("LONG BREAK", "34", "🌴"),
    "timer": ("TIMER", "33", "🍅"),
}
HINT = "space pause · s skip · r restart · +/- 1 min · q quit"


class Tray:
    """'🍅 12:34' in the top bar via AppIndicator; a no-op if that isn't available."""
    indicator = keys = label = None

    def start(self):
        if AppIndicator3 is None or not Gtk.init_check()[0]:
            return
        self.keys, send = os.pipe()  # menu clicks reach read_key() as key presses
        menu = Gtk.Menu()
        for text, key in (("Start / pause", " "), ("Skip", "s"), ("Quit", "q")):
            item = Gtk.MenuItem(label=text)
            item.connect("activate", lambda _, k=key: os.write(send, k.encode()))
            menu.append(item)
        menu.show_all()
        # no icon shows a '…' placeholder; GNOME draws images this wide at their real size
        icon = os.path.join(GLib.get_user_runtime_dir(), "pomo-blank.svg")
        with contextlib.suppress(OSError), open(icon, "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="2" height="1"/>')
        self.indicator = AppIndicator3.Indicator.new(
            "pomo", icon, AppIndicator3.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_menu(menu)
        self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        threading.Thread(target=Gtk.main, daemon=True).start()

    def set(self, label):
        if self.indicator and label != self.label:  # only touch GTK once a second
            self.label = label
            GLib.idle_add(self.indicator.set_label, label, "")


tray = Tray()


def fmt(secs):
    secs = max(0, math.ceil(secs))
    h, rest = divmod(secs, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m:02}:{s:02}"


def big(text, scale):
    rows = []
    for r in range(5):
        glyphs = ["".join(("██" if px == "#" else "  ") * scale for px in FONT[ch][r]) for ch in text]
        rows += [("  " * scale).join(glyphs)] * scale
    return rows


def draw(kind, remaining, total, info, status):
    cols, rows = shutil.get_terminal_size()
    label, color, emoji = PHASES[kind]
    t = fmt(remaining)
    tray.set(f"{emoji} {t}" + (" ⏸" if status else ""))
    style = ("2;" if status else "1;") + color  # dim while paused
    digits = [t]
    for scale in (4, 3, 2, 1):  # biggest digits that fit
        candidate = big(t, scale)
        if len(candidate[0]) <= cols - 4 and len(candidate) + 9 <= rows:
            digits = candidate
            break
    bar_w = len(digits[0]) if len(digits) > 1 else min(30, cols - 4)
    filled = max(0, min(bar_w, round(bar_w * (1 - remaining / total)))) if total > 0 else bar_w
    lines = [(label, "1;" + color), (info, color), ("", ""),
             *[(d, style) for d in digits], ("", ""),
             ("█" * filled + "░" * (bar_w - filled), color), ("", ""),
             (status, "1"), ("", ""), (HINT, "2")]
    if len(lines) > rows:  # tiny terminal: one line
        lines = [(f"{label} {t} {status}", style)]
    out = ["\x1b[K"] * ((rows - len(lines)) // 2)
    for text, sty in lines:
        text = text[:cols]
        pad = " " * ((cols - len(text)) // 2)
        out.append(f"{pad}\x1b[{sty}m{text}\x1b[0m\x1b[K" if text else "\x1b[K")
    title = f"\x1b]0;{label.lower()} {t}\x07"  # remaining time in the tab title
    sys.stdout.write(title + "\x1b[H" + "\n".join(out) + "\x1b[J")
    sys.stdout.flush()


def read_key(timeout):
    fds = [sys.stdin.fileno()] + ([tray.keys] if tray.keys is not None else [])
    ready = select.select(fds, [], [], timeout)[0]
    if not ready:
        return ""
    data = os.read(ready[0], 64).decode(errors="ignore")
    return "" if data.startswith("\x1b") else data[:1].lower()  # ignore arrow keys etc.


def run(kind, seconds, info, wait):
    """Count down one phase. Returns 'done', 'skip' or 'quit'."""
    total = remaining = seconds
    paused = waiting = wait
    deadline = time.monotonic() + remaining
    while True:
        if not paused:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "done"
        status = "press space to start" if waiting else "PAUSED" if paused else ""
        draw(kind, remaining, total, info, status)
        # wake up right when the displayed second changes
        key = read_key(0.25 if paused else min(0.25, remaining % 1 + 0.01))
        if key in (" ", "p", "\r", "\n"):
            paused, waiting = not paused, False
            if paused:
                remaining = deadline - time.monotonic()
            else:
                deadline = time.monotonic() + remaining
        elif key in ("s", "n"):
            return "skip"
        elif key == "q":
            return "quit"
        elif key == "r":
            total = remaining = seconds
            deadline = time.monotonic() + remaining
        elif key in ("+", "="):
            total, remaining, deadline = total + 60, remaining + 60, deadline + 60
        elif key in ("-", "_"):
            cut = min(60, remaining)
            total, remaining, deadline = total - cut, remaining - cut, deadline - cut


def notify(title, body):
    if shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "-a", "pomo", title, body], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        sys.stdout.write("\a")  # fall back to the terminal bell
        sys.stdout.flush()


@contextlib.contextmanager
def fullscreen():
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    # alternate screen, hide cursor, save window title
    sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[22;0t")
    try:
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\x1b[23;0t\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()


def duration(s):
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s) * 60
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", s)
    if not m or not any(m.groups()):
        raise argparse.ArgumentTypeError(f"bad duration {s!r} (try 10m, 90s, 1h30m)")
    h, mins, secs = (int(g or 0) for g in m.groups())
    return h * 3600 + mins * 60 + secs


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("duration", nargs="?", type=duration, help="run a single countdown instead of pomodoros")
    p.add_argument("-w", "--work", type=float, default=50, metavar="MIN", help="focus length (default 50)")
    p.add_argument("-s", "--short", type=float, default=10, metavar="MIN", help="short break (default 10)")
    p.add_argument("-l", "--long", type=float, default=30, metavar="MIN", help="long break (default 30)")
    p.add_argument("-b", "--breaks", type=int, default=3, metavar="N",
                   help="short breaks before a long break (default 3)")
    p.add_argument("-n", "--rounds", type=int, default=0, metavar="N",
                   help="stop after N focus sessions (default: keep going)")
    p.add_argument("-a", "--auto", action="store_true",
                   help="start the next phase right away instead of waiting for space")
    args = p.parse_args()
    if not sys.stdin.isatty():
        p.error("needs an interactive terminal")
    if args.breaks < 0:
        p.error("--breaks can't be negative")
    if min(args.work, args.short, args.long) <= 0:
        p.error("durations must be positive")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # restore the terminal on kill
    tray.start()

    minutes = {"focus": args.work, "short": args.short, "long": args.long}
    cycle = args.breaks + 1  # focus sessions per long break
    ended = completed = 0
    kind, wait = ("timer" if args.duration is not None else "focus"), False
    with fullscreen():
        try:
            while True:
                if kind == "timer":
                    secs, info = args.duration, ""
                elif kind == "focus":
                    secs, pos = minutes[kind] * 60, ended % cycle
                    dots = ["●"] * pos + ["◉"] + ["○"] * (cycle - pos - 1)
                    of = f" of {args.rounds}" if args.rounds else ""
                    info = f"#{ended + 1}{of}   " + " ".join(dots)
                else:
                    secs, pos = minutes[kind] * 60, ended % cycle or cycle
                    info = " ".join(["●"] * pos + ["○"] * (cycle - pos))

                result = run(kind, secs, info, wait)
                if result == "quit":
                    break
                if kind == "timer":
                    if result == "done":
                        notify("Time's up", f"{fmt(secs)} timer finished")
                    break
                if kind == "focus":
                    ended += 1
                    completed += result == "done"
                    if args.rounds and ended >= args.rounds:
                        if result == "done":
                            notify("Pomodoro", f"All {args.rounds} sessions done!")
                        break
                    nxt = "long" if ended % cycle == 0 else "short"
                    msg = ("Focus session done", f"Time for a {PHASES[nxt][0].lower()} ({minutes[nxt]:g} min)")
                else:
                    nxt = "focus"
                    msg = ("Break's over", f"Back to focus #{ended + 1} ({minutes[nxt]:g} min)")
                if result == "done":
                    notify(*msg)
                kind, wait = nxt, not args.auto
        except KeyboardInterrupt:
            pass
    if args.duration is None:
        print(f"{completed} pomodoro{'' if completed == 1 else 's'} completed.")


if __name__ == "__main__":
    main()
