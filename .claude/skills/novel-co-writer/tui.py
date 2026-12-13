# language: en
"""Terminal UI: the project on one screen, one key per command.

A writer who does not want to remember flags gets a menu. Every action runs
through ``novel.run()`` so messages, exit codes, and side effects are identical
to typing the command; this module owns layout and keys, never command logic.
"""

import argparse
import sys
import time
from pathlib import Path

try:
    import curses
except ImportError:  # pragma: no cover - Windows without windows-curses
    curses = None

import messages
import novel
import project_paths
import publishing

#: (command, argv tail). Order is the order a writer needs them.
ACTIONS = (
    ("doctor", ()),
    ("check", ()),
    ("cards", ()),
    ("report", ()),
    ("build", ()),
    ("snapshot", ()),
)


def dashboard(root):
    """Numbers the writer wants at a glance: title, chapters, words, target."""
    cfg = novel.load(root)
    chapters = []
    for path in novel.chapter_files(cfg):
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        chapters.append((path.stem, len(text.split())))
    target = cfg.get("daily_word_target") or cfg.get("target_kata") or 0
    return {
        "title": cfg.get("title", ""),
        "author": cfg.get("author", ""),
        "language": cfg.get("language", ""),
        "chapters": chapters,
        "words": sum(words for _, words in chapters),
        "target": int(target or 0),
        "ncw": project_paths.has_ncw(Path(root)),
    }


def lines(data, width=78):
    """Plain-text rendering of the dashboard; also the fallback screen."""
    out = [messages.t("tui.header", judul=data["title"] or "-")]
    if data["author"]:
        out.append(messages.t("tui.byline", penulis=data["author"]))
    out.append(messages.t("tui.meta", bab=len(data["chapters"]),
                          kata=data["words"], target=data["target"] or "-",
                          bahasa=data["language"] or "-"))

    out.append("")
    if not data["chapters"]:
        out.append(messages.t("tui.no_chapters"))
    for name, words in data["chapters"]:
        out.append(messages.t("tui.chapter_line", nama=name, kata=words))
    out.append("")
    out.append(messages.t("tui.actions"))
    for index, (command, _) in enumerate(ACTIONS, 1):
        out.append(messages.t("tui.action_line", nomor=index, perintah=command,
                              aksi=messages.t("tui.action." + command)))
    return out


def run(root, argv):
    """Run one action in-process; return its combined output."""
    code, out, err = novel.run(["--dir", str(root)] + list(argv))
    text = (out + err).strip()
    if code != 0:
        text += "\n" + messages.t("tui.exit_code", kode=code)
    return text


def _read_key(stdscr):
    """Decode one key, including arrow sequences curses cannot map here.

    A bare ESC is quit; ESC followed by ``[A``/``[B`` is an arrow. Some
    terminals and TERM values leave the sequence undecoded, so the bytes are
    read directly instead of trusting keypad().
    """
    key = stdscr.getch()
    if key != 27:
        return key
    stdscr.nodelay(True)
    seq, deadline = "", time.monotonic() + 0.05
    try:
        while len(seq) < 2 and time.monotonic() < deadline:
            nxt = stdscr.getch()
            if nxt == -1:
                time.sleep(0.005)
                continue
            seq += chr(nxt)
    finally:
        stdscr.nodelay(False)
    return {"[A": curses.KEY_UP, "[B": curses.KEY_DOWN}.get(seq, 27)


def _draw(stdscr, data, selected, output):
    height, width = stdscr.getmaxyx()
    stdscr.erase()
    for row, text in enumerate(lines(data)[:height - 3]):
        stdscr.addnstr(row, 1, text, width - 2)
    body = output.splitlines() or [messages.t("tui.output_empty")]
    top = max(0, height - 3 - len(body))
    for row, text in enumerate(body[:height - 4], top):
        stdscr.addnstr(row, 1, text, width - 2)
    hint = messages.t("tui.keys")
    stdscr.addnstr(height - 2, 1, hint, width - 2, curses.A_REVERSE)
    for row in range(len(data["chapters"]), 0, -1):
        if row == selected:
            stdscr.addnstr(height - 3, 1, " " * (width - 2), width - 2, curses.A_REVERSE)
            break
    stdscr.refresh()


def _loop(stdscr, root):
    curses.curs_set(0)
    # Without keypad, an arrow key arrives as a bare ESC and would read as quit.
    stdscr.keypad(True)
    selected, output = 0, ""
    while True:
        data = dashboard(root)
        _draw(stdscr, data, selected, output)
        key = _read_key(stdscr)
        if key in (ord("q"), 27):
            return 0
        if key in (curses.KEY_DOWN, ord("j")):
            selected = (selected + 1) % len(ACTIONS)
        elif key in (curses.KEY_UP, ord("k")):
            selected = (selected - 1) % len(ACTIONS)
        elif key == ord("r"):
            output = ""
        elif key in (curses.KEY_ENTER, 10, 13):
            command, tail = ACTIONS[selected]
            output = run(root, [command] + list(tail))


def cmd_tui(args):
    root = Path(args.dir).resolve()
    if args.plain or curses is None or not sys.stdout.isatty():
        for text in lines(dashboard(root)):
            print(text)
        return 0
    return curses.wrapper(_loop, root)


def register(sub):
    p = sub.add_parser(
        "tui",
        help=messages.t("help.tui.help"),
        description=messages.t("help.tui.description"),
        epilog=messages.t("help.tui.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--plain", action="store_true",
                   help=messages.t("help.tui.plain"))
    p.set_defaults(func=cmd_tui)
