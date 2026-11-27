#!/usr/bin/env python3
import json
import sys
import os
import hashlib
import re
import subprocess
import unicodedata
import glob
import fcntl
import tempfile
from datetime import datetime

RESET = "\033[0m"
BOLD = "\033[1m"


def rgb(r, g, b):
    return f"\033[38;2;{r};{g};{b}m"


# cute pink palette 🌸
BABY = rgb(255, 192, 214)    # baby pink
PINK = rgb(255, 143, 186)    # bubblegum
HOT = rgb(255, 92, 160)      # hot pink
ROSE = rgb(230, 57, 112)     # rose (context getting full)
LILAC = rgb(203, 166, 247)   # lilac
PEACH = rgb(255, 183, 161)   # peach
GRAY = rgb(181, 146, 166)    # dusty mauve
SEP = f"{GRAY}♡{RESET}"


def get_color_for_percentage(percent):
    if percent is None:
        return GRAY
    if percent < 50:
        return BABY
    elif percent < 75:
        return HOT
    else:
        return ROSE


def format_cost(cost_usd):
    if cost_usd is None or cost_usd == 0:
        return "$0.00"
    if cost_usd < 0.01:
        return "<$0.01"
    elif cost_usd < 1.0:
        return f"${cost_usd:.3f}"
    else:
        return f"${cost_usd:.2f}"


def format_tokens(tokens):
    if tokens is None:
        tokens = 0
    if tokens < 1000:
        return str(tokens)
    elif tokens < 1000000:
        return f"{tokens/1000:.1f}K"
    else:
        return f"{tokens/1000000:.1f}M"


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def get_context_bar(percent, width=10):
    # thin framed bar, 1/8-cell precision, each cell a deeper pink 🩷
    percent = max(0, min(100, percent or 0))
    eighths = round(width * 8 * percent / 100)
    partials = " ▏▎▍▌▋▊▉"
    cells = []
    for i in range(width):
        fill = max(0, min(8, eighths - i * 8))
        color = rgb(*lerp((255, 200, 221), (230, 57, 112), i / (width - 1)))
        cells.append(f"{color}{'█' if fill == 8 else partials[fill]}")
    return f"{GRAY}▕{''.join(cells)}{GRAY}▏{RESET}"


def short_tokens(n):
    # 126000 → 126k, 1000000 → 1M, 1100000 → 1.1M
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n / 1000:.0f}k"
    return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"


def format_duration(ms):
    mins = int((ms or 0) / 60000)
    if mins < 60:
        return f"{mins}m"
    return f"{mins // 60}h {mins % 60:02d}m"


def greeting():
    now = datetime.now()
    h = now.hour
    if 5 <= h < 12:
        icon, text = "🌤", "good morning"
    elif 12 <= h < 17:
        icon, text = "🌻", "good afternoon"
    elif 17 <= h < 21:
        icon, text = "🌇", "good evening"
    else:
        icon, text = "🌙", "good night"
    clock = now.strftime("%I:%M%p").lstrip("0").lower()
    return f"{icon} {text} · {clock}"


MOODS = [
    "(◕‿◕✿) you got this",
    "ʕ•ᴥ•ʔ one step at a time",
    "(｡♥‿♥｡) you're doing great",
    "(ﾉ◕ヮ◕)ﾉ*:･ﾟ✧ ship it",
    "( ˘ ³˘)♥ drink some water",
    "(っ˘ω˘ς) tiny bugs, big hugs",
    "₍ᐢ•ﻌ•ᐢ₎ bunny believes in you",
    "(✿◠‿◠) breathe, then code",
    "٩(◕‿◕｡)۶ almost there",
    "(=^･ω･^=) meow, keep going",
]


def mood(session_id):
    key = session_id or str(datetime.now().date())
    return MOODS[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(MOODS)]


# ── shared state files 🗂 ─────────────────────────────────────────────────────
def update_state(path, change):
    # Several sessions refresh at once, so the read-modify-write runs under a lock
    # (or one session drops another's entry), and the write is a rename so a
    # reader never sees half a file.
    with open(path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = change(read_state(path))
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
        with os.fdopen(fd, "w") as f:
            json.dump(state, f)
        os.replace(tmp, path)
        return state


def read_state(path):
    try:
        with open(path) as f:
            state = json.load(f)
    except Exception:
        return {}
    return state if isinstance(state, dict) else {}


# ── today's spend 💸 ──────────────────────────────────────────────────────────
# Claude only reports the running session's cost, so every session records its
# latest total here and "today" is the sum. A session that was already running
# at midnight counts only what it spent after midnight.
LEDGER = os.path.expanduser("~/.claude/scripts/status-cost.json")


def record_session_cost(ledger, today, session_id, cost):
    if ledger.get("date") != today:
        ledger = start_day(ledger, today)
    entry = ledger["sessions"].setdefault(session_id, {"start": 0, "now": cost})
    if cost < entry["now"]:
        # a resumed session restarts its counter at 0; keep what it already spent today
        entry["start"] -= entry["now"]
    entry["now"] = cost
    entry.pop("carried", None)
    return ledger


def start_day(ledger, today):
    # What a live session spent so far belongs to yesterday, so it carries over
    # with start = now. A carried session that never refreshed all day has ended
    # and is dropped at the next rollover, so the file doesn't grow forever.
    return {"date": today, "sessions": {
        sid: {"start": s.get("now", 0), "now": s.get("now", 0), "carried": True}
        for sid, s in ledger.get("sessions", {}).items()
        if not s.get("carried")
    }}


def today_cost(session_id, cost):
    if not session_id:
        return cost
    try:
        today = str(datetime.now().date())
        ledger = update_state(LEDGER, lambda l: record_session_cost(l, today, session_id, cost))
        return sum(max(0, s["now"] - s["start"]) for s in ledger["sessions"].values())
    except Exception:
        return cost


# ── session tokens 🍬 ─────────────────────────────────────────────────────────
# The context window only shows what's in context now; the session's real
# in/out totals live in its transcript (plus its subagents' transcripts). Those
# grow to many MB, so each file's running total and read offset are kept here
# and a refresh parses only the lines appended since the last one.
TOKEN_ROLLUP = os.path.expanduser("~/.claude/scripts/status-tokens.json")
INPUT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
# A streamed reply is written as several lines repeating the same message id and
# usage; the repeats sit close together, so remembering the last few ids is enough.
RECENT_IDS = 10


def session_transcripts(transcript_path):
    stem = os.path.splitext(transcript_path)[0]
    return [transcript_path] + glob.glob(os.path.join(stem, "subagents", "*.jsonl"))


def catch_up(rollup, paths, today):
    # files not seen today belong to finished sessions; drop them so the rollup
    # stays small (a resumed session just re-reads its file once)
    files = {p: f for p, f in rollup.get("files", {}).items() if f.get("seen") == today}
    for path in paths:
        entry = files.setdefault(path, {"offset": 0, "in": 0, "out": 0, "ids": []})
        entry["seen"] = today
        if os.path.getsize(path) > entry["offset"]:
            read_new_usage(path, entry)
    return {"files": files}


def read_new_usage(path, entry):
    with open(path, "rb") as f:
        f.seek(entry["offset"])
        for line in f:
            if not line.endswith(b"\n"):
                break  # still being written; read it next refresh
            entry["offset"] += len(line)
            message = usage_message(line)
            if message is None or message.get("id") in entry["ids"]:
                continue
            usage = message["usage"]
            entry["in"] += sum(usage.get(k) or 0 for k in INPUT_KEYS)
            entry["out"] += usage.get("output_tokens") or 0
            entry["ids"] = (entry["ids"] + [message.get("id")])[-RECENT_IDS:]


def usage_message(line):
    if b'"usage"' not in line:
        return None
    try:
        message = json.loads(line).get("message")
    except Exception:
        return None
    return message if isinstance(message, dict) and isinstance(message.get("usage"), dict) else None


def session_tokens(transcript_path):
    if not transcript_path or not os.path.exists(transcript_path):
        return None
    try:
        paths = session_transcripts(transcript_path)
        today = str(datetime.now().date())
        rollup = update_state(TOKEN_ROLLUP, lambda r: catch_up(r, paths, today))
        entries = [rollup["files"][p] for p in paths]
        return sum(e["in"] for e in entries), sum(e["out"] for e in entries)
    except Exception:
        return None


def cost_label(data):
    cost = (data.get("cost") or {}).get("total_cost_usd", 0) or 0
    today = today_cost(data.get("session_id"), cost)
    return f"{PEACH}{format_cost(cost)}{GRAY} session{RESET} {PEACH}{format_cost(today)}{GRAY} today{RESET}"


def tokens_label(data):
    totals = session_tokens(data.get("transcript_path"))
    if totals is None:
        return ""
    tokens_in, tokens_out = totals
    return f"{GRAY}{format_tokens(tokens_in)}↑ {format_tokens(tokens_out)}↓{RESET}"


# Claude draws the status line a little in from the window edge and wraps a
# line that is even one column too long, so pinned text stops this far short.
EDGE_MARGIN = 4


def visible_width(text):
    # emoji and CJK take two columns, combining marks none, ANSI colours none
    width = 0
    for ch in ANSI_RE.sub("", text):
        if unicodedata.combining(ch) or ch == "\ufe0f":
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def pin_right(left, right, separator):
    # Claude passes the window width as COLUMNS; without it, or when the window
    # is too narrow, the right part just follows the left one.
    if not right:
        return left
    try:
        columns = int(os.environ.get("COLUMNS", ""))
    except ValueError:
        return left + separator + right
    pad = columns - EDGE_MARGIN - visible_width(left) - visible_width(right)
    return left + (" " * pad if pad >= 2 else separator) + right


def git_dirty(cwd):
    try:
        out = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, timeout=1,
        )
        return out.returncode == 0 and bool(out.stdout.strip())
    except Exception:
        return False


# ── switchable styles 🎀 ──────────────────────────────────────────────────────
# python3 status.py --style cute|petal   python3 status.py --color pink|blossom|sakura
CONFIG = os.path.expanduser("~/.claude/scripts/status-style.json")
STYLES = ("cute", "petal")
COLORS = ("pink", "blossom", "sakura")


def load_config():
    try:
        with open(CONFIG) as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}
    style = cfg.get("style") if cfg.get("style") in STYLES else "petal"
    color = cfg.get("color") if cfg.get("color") in COLORS else "pink"
    return style, color


def save_config(style, color):
    with open(CONFIG, "w") as f:
        json.dump({"style": style, "color": color}, f)


ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def recolor(line, color):
    # "pink" keeps each segment's own colours; the others repaint the plain text
    if color == "pink":
        return line
    plain = ANSI_RE.sub("", line)
    if color == "sakura":
        return f"{rgb(255, 168, 200)}{plain}{RESET}"
    stops = [(255, 200, 221), (255, 92, 160), (203, 166, 247)]  # blossom
    n = max(1, len(plain) - 1)
    out = []
    for i, ch in enumerate(plain):
        span = i / n * (len(stops) - 1)
        j = min(len(stops) - 2, int(span))
        out.append(rgb(*lerp(stops[j], stops[j + 1], span - j)) + ch)
    return "".join(out) + RESET


def set_from_args(argv):
    style, color = load_config()
    if argv[0] == "--style" and len(argv) > 1 and argv[1] in STYLES:
        style = argv[1]
    elif argv[0] == "--color" and len(argv) > 1 and argv[1] in COLORS:
        color = argv[1]
    else:
        print(f"usage: status.py --style {'|'.join(STYLES)}  or  --color {'|'.join(COLORS)}")
        return
    save_config(style, color)
    print(f"🌸 statusline: style={style} color={color}")


def model_label(data):
    # "Opus 5.5 (high)" — effort is absent on models without effort support
    name = (data.get('model') or {}).get('display_name', 'Unknown')
    effort = (data.get('effort') or {}).get('level')
    return f"{name} ({effort})" if effort else name


def main():
    try:
        data = json.load(sys.stdin)

        model = data.get('model', {})
        model_name = model_label(data)

        workspace = data.get('workspace', {})
        current_dir = workspace.get('current_dir', '/')
        dir_name = os.path.basename(current_dir) or '/'

        cost_data = data.get('cost', {})
        lines_added = cost_data.get('total_lines_added', 0) or 0
        lines_removed = cost_data.get('total_lines_removed', 0) or 0

        context = data.get('context_window', {})
        used_percent = context.get('used_percentage', 0) or 0

        git_info = ""
        if os.path.exists('.git'):
            try:
                with open('.git/HEAD', 'r') as f:
                    ref = f.read().strip()
                    if ref.startswith('ref: refs/heads/'):
                        branch = ref.replace('ref: refs/heads/', '')
                        git_info = f"{SEP} {LILAC}🎀 {branch}{RESET}"
            except Exception:
                pass

        components = []
        components.append(f"{BOLD}{HOT}🌸 {model_name}{RESET}")
        components.append(f"{SEP} {PINK}🌷 {dir_name}{RESET}")

        if git_info:
            components.append(git_info)

        cost_str = cost_label(data)
        components.append(f"{SEP} {cost_str}")

        context_color = get_color_for_percentage(used_percent)
        context_bar = get_context_bar(used_percent, width=10)
        # window size: from Claude if it sends it, else guess from the model id ([1m] = 1M)
        window = context.get('context_window_size') or (
            1_000_000 if '[1m]' in (model.get('id') or '').lower() else 200_000
        )
        ctx_size = f"{GRAY}{short_tokens(int(window * used_percent / 100))}/{short_tokens(window)}{RESET}"
        components.append(
            f"{SEP} {context_color}🌼 ctx{RESET} {context_bar} {context_color}{used_percent:.0f}%{RESET} {ctx_size}"
        )

        tokens_str = tokens_label(data)

        line2 = [
            f"{PEACH}⏰ {format_duration(cost_data.get('total_duration_ms'))}{RESET}",
            f"{LILAC}{greeting()}{RESET}",
        ]
        if lines_added > 0 or lines_removed > 0:
            line2.append(f"{PINK}✿ +{lines_added}{RESET} {LILAC}-{lines_removed}{RESET}")
        if git_dirty(current_dir):
            line2.append(f"{HOT}✨ dirty{RESET}")
        line2.append(f"{BABY}{mood(data.get('session_id'))}{RESET}")

        style, color = load_config()
        if style == "petal":
            petal = f"{PINK} · {RESET}"
            left = petal.join([
                f"{BOLD}{HOT}🌸 {model_name}{RESET}",
                f"{context_color}ctx{RESET} {context_bar} {context_color}{used_percent:.0f}%{RESET} {ctx_size}",
                cost_str,
            ])
            rows = [pin_right(left, tokens_str, petal)]
        else:
            tokens = f"{GRAY}({RESET}{tokens_str}{GRAY}) ˚ʚɞ˚{RESET}" if tokens_str else ""
            rows = [pin_right(" ".join(components), tokens, " "), f" {SEP} ".join(line2)]
        for row in rows:
            print(recolor(row, color))

    except Exception as e:
        print(f"{ROSE}🥀 status error: {str(e)}{RESET}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        set_from_args(sys.argv[1:])
    else:
        main()
