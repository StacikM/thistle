"""Terminal niceties for the thistle CLI: colour, symbols, a progress bar for builds, an arrow-key menu.

Standard library only, like the rest of the CLI. Everything here is for a person at a terminal: when the output goes
into a pipe (the Thistle Editor reads it that way, so does CI) or NO_COLOR is set, nothing is coloured and builds
print cmake's own output exactly as before. THISTLE_COLOR=1 forces colour on, which is how the tests look at it.
"""
import difflib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

_vt_ready = None


def _enable_windows_vt() -> bool:
    """Windows consoles only understand colour codes once asked to. False if this console can't."""
    global _vt_ready
    if _vt_ready is not None:
        return _vt_ready
    _vt_ready = False
    if os.name != "nt":
        _vt_ready = True
        return True
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            _vt_ready = bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004)) or bool(mode.value & 0x0004)
    except Exception:
        _vt_ready = False
    return _vt_ready


def color_enabled(stream=None) -> bool:
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("THISTLE_COLOR") == "1":
        return True
    if not hasattr(stream, "isatty") or not stream.isatty() or os.environ.get("TERM") == "dumb":
        return False
    return _enable_windows_vt()


def interactive(stream=None) -> bool:
    """True when a person is looking at this: a progress bar and a menu make sense."""
    stream = stream or sys.stdout
    return bool(hasattr(stream, "isatty") and stream.isatty() and os.environ.get("TERM") != "dumb"
                and not os.environ.get("THISTLE_PLAIN"))


_CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "blue": "34", "magenta": "35", "cyan": "36"}


def paint(text: str, *styles: str, stream=None) -> str:
    if not styles or not color_enabled(stream):
        return text
    return "\033[" + ";".join(_CODES[s] for s in styles) + "m" + text + "\033[0m"


def _can_encode(sample: str) -> bool:
    try:
        sample.encode(getattr(sys.stdout, "encoding", None) or "ascii")
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def symbols() -> dict:
    if _can_encode("✓✗⚠▸█░"):
        return {"ok": "✓", "fail": "✗", "warn": "⚠", "arrow": "▸", "full": "█", "empty": "░", "dot": "•"}
    return {"ok": "+", "fail": "x", "warn": "!", "arrow": ">", "full": "#", "empty": "-", "dot": "*"}


def ok(msg: str) -> None:
    print(paint(symbols()["ok"], "green", "bold") + " " + msg)


def warn(msg: str) -> None:
    print(paint(symbols()["warn"], "yellow", "bold", stream=sys.stderr) + " " + msg, file=sys.stderr)


def fail(msg: str) -> None:
    print(paint(symbols()["fail"], "red", "bold", stream=sys.stderr) + " " + msg, file=sys.stderr)


def heading(msg: str) -> None:
    print(paint(msg, "bold"))


def table(rows, indent: int = 2) -> None:
    """rows: (name, description) or (state, name, description) tuples, columns lined up."""
    if not rows:
        return
    widths = [max(len(_plain(r[i])) for r in rows) for i in range(len(rows[0]) - 1)]
    for row in rows:
        cells = [r + " " * (w - len(_plain(r))) for r, w in zip(row[:-1], widths)]
        print(" " * indent + "  ".join(cells) + "  " + row[-1])


def _plain(text: str) -> str:
    return re.sub(r"\033\[[0-9;]*m", "", text)


def suggest(word: str, choices) -> "str | None":
    match = difflib.get_close_matches(word, list(choices), n=1, cutoff=0.6)
    return match[0] if match else None


# --- builds, with a progress bar ------------------------------------------------

_PROGRESS = (re.compile(r"^\[\s*(\d+)/(\d+)\]\s*(.*)"),   # Ninja: [12/96] Building CXX object ...
             re.compile(r"^\[\s*(\d+)%\]\s*(.*)"))        # Makefiles: [ 45%] Building CXX object ...


def parse_progress(line: str):
    """(fraction 0..1, what it's doing) for a line of ninja or make output, else None."""
    m = _PROGRESS[0].match(line)
    if m and int(m.group(2)) > 0:
        return min(int(m.group(1)) / int(m.group(2)), 1.0), m.group(3)
    m = _PROGRESS[1].match(line)
    if m:
        return int(m.group(1)) / 100.0, m.group(2)
    return None


def render_bar(fraction: float, width: int) -> str:
    sym = symbols()
    filled = int(round(max(0.0, min(fraction, 1.0)) * width))
    return paint(sym["full"] * filled, "cyan") + paint(sym["empty"] * (width - filled), "dim")


def _short(text: str, room: int) -> str:
    text = re.sub(r"^(Building|Linking|Generating|Scanning)\s+(\S+\s+)?(object\s+)?", lambda m: m.group(1) + " ", text)
    return text if len(text) <= room else "…" + text[-(room - 1):] if _can_encode("…") else text[-room:]


def run_condensed(cmd: list, label: str, log_path: Path, verbose: bool = False, force: bool = False) -> int:
    """Runs a build command showing one progress line, and writing everything it prints to log_path. A failure prints the
    end of that output and where the rest is. Verbose, or output that isn't a terminal, runs it the old way: the
    command's own output, unchanged. `force` is for tests, which aren't on a terminal."""
    if verbose or not (force or interactive()):
        print("$ " + " ".join(str(c) for c in cmd))
        sys.stdout.flush()
        return subprocess.call([str(c) for c in cmd])
    log_path.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    state = {"fraction": None, "doing": "", "lines": 0, "done": False}
    lock = threading.Lock()
    sym = symbols()
    spin = "|/-\\"

    def draw() -> None:
        cols = shutil.get_terminal_size((80, 20)).columns
        with lock:
            elapsed = time.time() - start
            frac, doing = state["fraction"], state["doing"]
            head = f"{paint(label, 'bold')} "
            if frac is not None:
                bar_w = 24
                text = f"{head}{render_bar(frac, bar_w)} {int(frac * 100):3d}%  {elapsed:4.0f}s  "
                room = cols - len(_plain(text)) - 1
            else:
                text = f"{head}{paint(spin[int(elapsed * 8) % 4], 'cyan')} {elapsed:4.0f}s  "
                room = cols - len(_plain(text)) - 1
            sys.stdout.write("\r\033[K" + text + (paint(_short(doing, max(room, 10)), "dim") if room > 10 else ""))
            sys.stdout.flush()

    def ticker() -> None:
        while not state["done"]:
            draw()
            time.sleep(0.125)

    proc = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1)
    thread = threading.Thread(target=ticker, daemon=True)
    thread.start()
    tail = []
    try:
        with open(log_path, "w", encoding="utf-8") as log:
            log.write("$ " + " ".join(str(c) for c in cmd) + "\n")
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                log.write(line + "\n")
                tail.append(line)
                del tail[:-60]
                got = parse_progress(line)
                with lock:
                    state["lines"] += 1
                    if got:
                        state["fraction"], state["doing"] = got
                    elif line.strip():
                        state["doing"] = line.strip()
        code = proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        state["done"] = True
        thread.join()
        sys.stdout.write("\r\033[K")
        raise
    state["done"] = True
    thread.join()
    sys.stdout.write("\r\033[K")
    elapsed = time.time() - start
    if code == 0:
        print(f"{paint(sym['ok'], 'green', 'bold')} {label} {paint(f'({elapsed:.1f}s)', 'dim')}")
    else:
        print(f"{paint(sym['fail'], 'red', 'bold')} {label} failed {paint(f'({elapsed:.1f}s)', 'dim')}")
        for line in tail[-40:]:
            print("  " + line)
        print(f"full output: {log_path}")
    sys.stdout.flush()
    return code


# --- an arrow-key menu ---------------------------------------------------------

def read_key() -> str:
    """One key press: 'up', 'down', 'enter', 'esc', or the character typed."""
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
        return {"\r": "enter", "\x1b": "esc", "\x03": "esc"}.get(ch, ch)
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        # Read the file descriptor itself: sys.stdin's own buffer would swallow the rest of an arrow key's bytes, and
        # the select() below would then wait for bytes that were already read.
        ch = os.read(fd, 1).decode("utf-8", "replace")
        if ch == "\x1b":
            if select.select([fd], [], [], 0.05)[0]:
                rest = os.read(fd, 2).decode("ascii", "replace")
                return {"[A": "up", "[B": "down", "OA": "up", "OB": "down"}.get(rest, "")
            return "esc"
        return {"\n": "enter", "\r": "enter", "\x03": "esc"}.get(ch, ch)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def choose(title: str, options: list, hint: str = "") -> "int | None":
    """options: list of (label, description). Returns the index picked, or None for q / Esc. Up and Down move, Enter picks,
    a number picks directly. Without a terminal on stdin it asks for a number instead."""
    sym = symbols()
    if not (sys.stdin.isatty() and interactive()):
        print(title)
        for i, (label, desc) in enumerate(options, 1):
            print(f"  {i}. {label}" + (f" - {desc}" if desc else ""))
        try:
            answer = input("number (blank to quit): ").strip()
        except EOFError:
            return None
        return int(answer) - 1 if answer.isdigit() and 1 <= int(answer) <= len(options) else None
    index = 0
    width = max(len(label) for label, _ in options)
    lines = len(options) + 3

    def draw(first: bool) -> None:
        if not first:
            sys.stdout.write(f"\033[{lines}A")
        sys.stdout.write("\033[K" + paint(title, "bold") + "\n")
        for i, (label, desc) in enumerate(options):
            pointer = paint(sym["arrow"], "cyan", "bold") if i == index else " "
            name = paint(label.ljust(width), "bold", "cyan") if i == index else label.ljust(width)
            sys.stdout.write(f"\033[K {pointer} {name}  {paint(desc, 'dim')}\n")
        sys.stdout.write("\033[K\n\033[K" + paint(hint or "up/down to move, enter to choose, q to quit", "dim") + "\n")
        sys.stdout.flush()

    sys.stdout.write("\033[?25l")  # hide the cursor
    try:
        draw(True)
        while True:
            key = read_key()
            if key in ("up", "k"):
                index = (index - 1) % len(options)
            elif key in ("down", "j"):
                index = (index + 1) % len(options)
            elif key == "enter":
                return index
            elif key in ("q", "esc"):
                return None
            elif key.isdigit() and 1 <= int(key) <= len(options):
                return int(key) - 1
            draw(False)
    finally:
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        answer = input(f"{paint(prompt, 'bold')}{suffix}: ").strip()
    except EOFError:
        return default
    return answer or default
