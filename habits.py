#!/usr/bin/env python3
"""habits.py - a minimal terminal habit tracker. Python 3.8+, stdlib only.

usage: habits.py [CONFIG]        (default: ~/.config/habits.yaml)

CONFIG is a small subset of YAML. List order sets the number keys (1-9, then 0):

    log: ~/notes/habits.log         # optional; default ~/.local/share/habits.log
    first-weekday: monday           # optional; or sunday
    shift-keys: '!"£$%^&*()'        # optional: what Shift+1..9,0 types (default US: !@#$%^&*())
    habits:
      - id: 1
        name: Exercise
        streak: days-maintained     # optional: days-maintained | days-since
        weekly-min: 3               # optional: weekly-min and/or weekly-max
      - id: 2
        name: Reading
        colour: "#7aa2f7"           # optional: a name, 0-255, or "#rrggbb"
      - id: 7
        name: Coffee
        colour: red
        streak: days-since
        weekly-max: 10
        per-day: 5                  # optional: times it can be logged per day (default 1)

The log has one line per day with entries, e.g. "2026-12-16 1,7,7" (coffee
twice). It only ever contains dates and IDs, never habit names. A relative
log path is resolved against the config file's directory.

A habit's number key logs it once more on the selected day; past its per-day
limit it wraps back to none (so a once-a-day habit simply toggles), and
Shift+number removes one. Repeats count towards weekly quotas (not streaks),
and show as a superscript beside the day's dot: ●³.

Weekly quotas show this week's progress as pips beside the streaks:
    ≥3 ●●○     at least 3: two done, one still needed
    ≤2 ●·      at most 2: one used, one spare
    2–4 ●○··   a range: one done, one more needed, two more allowed
    ≤2 ●●+     a + means more than that happened (red if it broke a maximum)
with ✓ (met / within limit), ✗ (failed) or · (minimum not reached yet). The
calendar's "Wk" column shows the same mark for every week on screen.

keys: arrows/hjkl move · [ ] month · t today · 1-9,0 add · shift+1-9,0 remove · q quit
"""
import calendar, datetime as dt, os, re, signal, sys, termios, tty
from collections import Counter

PALETTE = [203, 221, 75, 114, 176, 80, 215, 141, 151, 247]
NAMED = dict(black=0, red=1, green=2, yellow=3, blue=4, magenta=5, cyan=6, white=7,
             grey=8, gray=8, orange=208, pink=211, purple=135)
DIM, BOLD, REV, RESET = '\033[2m', '\033[1m', '\033[7m', '\033[0m'
TODAY = '\033[1;38;5;214m'                             # bold + orange accent for today's date
FAINT = '\033[2;38;5;244m'                             # dim mid-grey: unfilled dots on the calendar
BAD = '\033[38;5;203m'                                 # red: the '+' for going over a weekly maximum
SUP = '  ²³⁴⁵⁶⁷⁸⁹⁺'                                     # superscript for a day's count (index = count)
DAY = dt.timedelta(days=1)
ARROWS = {'\033[D': 'h', '\033[B': 'j', '\033[A': 'k', '\033[C': 'l', '\033[5~': '[', '\033[6~': ']'}
MOVES = {'h': -1, 'l': 1, 'k': -7, 'j': 7}
HELP = 'arrows/hjkl move · [ ] month · t today · 1-9,0 add · shift+1-9,0 remove · q quit'
SHIFTED = '!@#$%^&*()'                                 # what Shift+1..9,0 types on a US keyboard
# (spaces between dots, cell padding, blank rows between weeks), roomiest first; each
# is tried with the legend beside the calendar, then below it, until one fits the terminal
SIZES = [(1, 3, 3), (1, 3, 2), (1, 2, 3), (1, 2, 2), (1, 2, 1), (1, 1, 2), (1, 1, 1), (0, 1, 1)]
LAYOUTS = [(side, *size) for side in (True, False) for size in SIZES]


def fg(colour):
    c = str(colour).strip().lower()
    if c.startswith('#'):
        return '\033[38;2;%d;%d;%dm' % tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    return f'\033[38;5;{NAMED.get(c, c)}m'


def load_config(path):
    """Top-level `key: value` pairs, plus one list of `- key: value` mappings."""
    cfg, items = {}, []
    for indent, dash, key, val in re.findall(r'(?m)^([ \t]*)(-[ \t]+)?([\w-]+)[ \t]*:[ \t]*(.*)',
                                             open(path, encoding='utf-8').read()):
        val = val[1:val.find(val[0], 1)] if val[:1] in ('"', "'") else val.split(' #')[0].strip()
        if dash:
            items.append({})
        (items[-1] if items and (indent or dash) else cfg)[key] = val
    return cfg, items


def load_log(path):
    """{date: Counter(id -> times logged)}; an ID repeated on a line was logged that many times."""
    log = {}
    for line in open(path, encoding='utf-8') if os.path.exists(path) else []:
        parts = line.replace(',', ' ').split()
        if parts and not parts[0].startswith('#'):
            d = dt.date.fromisoformat(parts[0])
            log[d] = log.get(d, Counter()) | Counter(parts[1:])  # a date twice (git merge): no double count
    return log


def save_log(path, log):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        for d in sorted(d for d in log if log[d]):
            f.write(f"{d} {','.join(sorted(log[d].elements(), key=lambda i: (len(i), i)))}\n")
    os.replace(path + '.tmp', path)  # atomic: a crash never leaves a half-written log


def streak(hid, kind, log, today):
    has = lambda d: hid in log.get(d, ())
    if kind == 'days-since':
        last = max((d for d in log if d <= today and has(d)), default=None)
        return 'never' if last is None else f'{(today - last).days}d since'
    if kind == 'days-maintained':
        d, n = today if has(today) else today - DAY, 0  # an unticked today doesn't break it yet
        while has(d):
            d, n = d - DAY, n + 1
        return f'{n}d in a row'
    return ''


def quota(h, log, start, today):
    """(label + pips, verdict) for the week from `start`, or None if the habit has no quota.
    Verdict: True = met / within limit, False = failed, None = minimum not reached yet."""
    if not h['goal']:
        return None
    (lo, hi), x = h['goal'], sum(log.get(start + DAY * i, {}).get(h['id'], 0) for i in range(7))
    label = f'≥{lo}' if hi is None else f'≤{hi}' if lo is None else f'{lo}–{hi}'
    over, short, ended = hi is not None and x > hi, lo is not None and x < lo, start + 7 * DAY <= today
    cap = max(lo or 0, hi or 0)       # a pip per expected event (done/needed/spare), then a column for '+' extras
    pips = ''.join(h['fg'] + '●' if i < x else h['fg'] + '○' if i < (lo or 0) else DIM + '·'
                   for i in range(cap)) + ((BAD if over else h['fg']) + '+' if x > cap else ' ')
    return f'{label:<3} {pips}{RESET}', False if over or short and ended else None if short else True


def mark(h, verdict):
    return h['fg'] + {True: '✓', False: '✗', None: DIM + '·'}[verdict] + RESET


def week_start(d, fwd):
    return d - DAY * ((d.weekday() - fwd) % 7)


def add_months(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return dt.date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def render(sel, today, habits, log, fwd, side, gap, pad, vgap):
    n, wk = len(habits), any(h['goal'] for h in habits)
    dw = n + gap * (n - 1)                             # width of one day's row of dots
    cw = max(dw, 2) + 2 * pad                          # cell width
    W, lp, dp = (7 + wk) * cw, (cw - 4) // 2, (cw - dw) // 2
    blank = [' ' * W]

    def cell(marks):                                   # marks: (glyph, superscript) per habit slot
        cols = [' '] * cw
        for i, (m, s) in enumerate(marks):
            cols[dp + i * (gap + 1)] = m
            if gap:                                    # the superscript sits in the gap after its dot
                cols[dp + i * (gap + 1) + 1] = s
        return ''.join(cols)

    def dot(h, day, faint):
        c = log.get(day, {}).get(h['id'], 0)
        if not c:
            return (FAINT + '·' + RESET if day <= today else ' '), ' '
        glyph = '●' if gap or c < 2 else str(min(c, 9))  # no gap for a superscript: show the count instead
        return faint + h['fg'] + glyph + RESET, faint + h['fg'] + SUP[min(c, 10)] + RESET

    labels = [calendar.day_abbr[(fwd + i) % 7][:2] for i in range(7)] + ['Wk'] * wk
    rows = (blank * (vgap - 1) + [BOLD + f'{sel:%B %Y}'.center(W) + RESET] + blank
            + [DIM + ''.join(f'{s:^{cw}}' for s in labels) + RESET] + blank * (vgap - 1))
    start = week_start(sel.replace(day=1), fwd)
    for w in range(6):                                 # always 6 weeks so the box never jumps
        days = [start + DAY * (7 * w + i) for i in range(7)]
        nums = dots = ''
        for day in days:
            faint = DIM if day.month != sel.month or day > today else ''
            style = (REV if day == sel else '') + (TODAY if day == today else faint)
            nums += ' ' * lp + style + f' {day.day:>2} ' + RESET + ' ' * (cw - 4 - lp)
            dots += cell([dot(h, day, faint) for h in habits])
        if wk:
            nums += ' ' * cw
            dots += cell([(mark(h, q[1]) if days[0] <= today and (q := quota(h, log, days[0], today)) else ' ',
                           ' ') for h in habits])
        rows += [nums, dots] + blank * vgap
    box = ([DIM + '╭' + '─' * (W + 2) + '╮' + RESET]
           + [DIM + '│ ' + RESET + r + DIM + ' │' + RESET for r in rows[:-1]]
           + [DIM + '╰' + '─' * (W + 2) + '╯' + RESET])
    streaks = [streak(h['id'], h['streak'], log, today) for h in habits]
    on, nw, sw = log.get(sel, {}), max(len(h['name']) for h in habits), max(map(len, streaks))
    legend = [BOLD + f'{sel:%A} {sel.day}' + RESET, '']
    for i, (h, s) in enumerate(zip(habits, streaks)):
        q = quota(h, log, week_start(today, fwd), today)
        legend.append(f"{DIM}{(i + 1) % 10}{RESET} {h['fg']}{'●' if h['id'] in on else '○'}"
                      f"{SUP[min(on.get(h['id'], 0), 10)]}{RESET} {h['name']:<{nw}}  {s:<{sw}}"
                      + (f'  {mark(h, q[1])} {q[0]}' if q else ''))
    foot = ['', DIM + HELP.center(W + 4) + RESET]
    if not side:
        return box + [''] + ['  ' + l for l in legend] + foot
    legend = [''] * vgap + legend + [''] * len(box)
    return [b + ' ' * (2 + pad) + s for b, s in zip(box, legend)] + foot


def draw(view):
    """Render with the roomiest layout that fits the terminal, centred."""
    cols, rows = os.get_terminal_size()
    for layout in LAYOUTS:
        lines = view(*layout)
        width = max(len(re.sub(r'\033\[[\d;]*m', '', l)) for l in lines)
        if width <= cols and len(lines) <= rows:
            break
    body = [''] * max(0, (rows - len(lines)) // 2) + [' ' * max(0, (cols - width) // 2) + l for l in lines]
    sys.stdout.write('\033[H' + '\n'.join(l + '\033[K' for l in body) + '\033[J')
    sys.stdout.flush()


def main():
    path = os.path.abspath(os.path.expanduser(sys.argv[1] if sys.argv[1:] else '~/.config/habits.yaml'))
    if not os.path.exists(path):
        sys.exit(f'No config at {path}\n\n{__doc__}')
    cfg, items = load_config(path)
    habits = []
    for i, h in enumerate(items[:10]):
        lo, hi = (int(h[k]) if h.get(k) else None for k in ('weekly-min', 'weekly-max'))
        habits.append(dict(id=h['id'], name=h.get('name', h['id']), streak=h.get('streak'),
                           goal=None if lo is None and hi is None else (lo, hi),
                           per_day=int(h.get('per-day') or 1),
                           fg=fg(h.get('colour') or h.get('color') or PALETTE[i])))
    if not habits:
        sys.exit(f'No habits defined in {path}')
    logpath = os.path.join(os.path.dirname(path), os.path.expanduser(cfg.get('log', '~/.local/share/habits.log')))
    fwd = 6 if cfg.get('first-weekday', '').lower().startswith('sun') else 0
    add, remove = dict(zip('1234567890', habits)), dict(zip(cfg.get('shift-keys') or SHIFTED, habits))
    log, today = load_log(logpath), dt.date.today()
    sel = today
    redraw = lambda *_: draw(lambda *layout: render(sel, today, habits, log, fwd, *layout))
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    signal.signal(signal.SIGWINCH, redraw)
    try:
        tty.setcbreak(fd)
        sys.stdout.write('\033[?1049h\033[?25l')      # alternate screen, hide cursor
        while True:
            redraw()
            k = os.read(fd, 16).decode(errors='ignore')
            k, today = ARROWS.get(k, k), dt.date.today()
            if k in ('q', '\033', ''):
                break
            if k in MOVES:
                sel += DAY * MOVES[k]
            elif k in ('[', ']'):
                sel = add_months(sel, 1 if k == ']' else -1)
            elif k == 't':
                sel = today
            elif (k in add or k in remove) and sel <= today:
                h, log = add.get(k) or remove[k], load_log(logpath)  # re-read so external edits survive
                c = log.setdefault(sel, Counter())
                c[h['id']] = (c[h['id']] + 1) % (h['per_day'] + 1) if k in add else max(c[h['id']] - 1, 0)
                log[sel] = +c                           # drop zero counts
                save_log(logpath, log)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write('\033[?25h\033[?1049l')
        sys.stdout.flush()


if __name__ == '__main__':
    main()
