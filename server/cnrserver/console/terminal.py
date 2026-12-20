from __future__ import annotations

import asyncio
import logging
import shlex
import sys
import threading
from pathlib import Path
from typing import Callable

from . import ALIASES, COMMANDS, Console, execute, lookup

log = logging.getLogger("cnrserver.console")

PROMPT = "cnr> "
PRIVATE = {"passwd", "adduser", "bindname"}


def _kinds() -> list[str]:
    from .builtin import KINDS
    return list(KINDS)


def _commands() -> list[str]:
    return sorted(COMMANDS)


def _levels() -> list[str]:
    return ["debug", "info", "warning", "error", "off", "default"]


def _loggers() -> list[str]:
    return ["http", "kbe", "photon", "game", "console", "plugins", *_levels()]


ARGUMENTS: dict[tuple[str, int], Callable[[], list[str]]] = {
    ("help", 1): _commands, ("give", 2): _kinds, ("take", 2): _kinds, ("items", 1): _kinds,
    ("log", 1): _loggers, ("log", 2): _levels,
}


def candidates(before_cursor: str) -> tuple[list[str], str]:
    parts = before_cursor.split(" ")
    word, done = parts[-1], [p for p in parts[:-1] if p]
    if not done:
        pool = sorted(set(COMMANDS) | set(ALIASES))
    else:
        cmd = lookup(done[0])
        fn = ARGUMENTS.get((cmd.name, len(done))) if cmd else None
        pool = fn() if fn else []
    low = word.lower()
    return [w for w in pool if w.lower().startswith(low)], word


async def run_line(con: Console, line: str) -> str:
    try:
        argv = shlex.split(line)
    except ValueError as exc:
        return f"error: {exc}"
    if not argv:
        return ""
    _, out = await execute(con, argv)
    return out


def request_stop(con: Console) -> None:
    request = getattr(con.running, "request_stop", None)
    if request is not None:
        request()


def start(con: Console, history_file: str):
    if sys.stdin is None or sys.stdout is None or not sys.stdin.isatty() or not sys.stdout.isatty():
        return None
    try:
        return PromptTerminal(con, history_file).start()
    except ImportError:
        log.info("console: install prompt_toolkit (pip install -r requirements.txt) for a prompt below the log")
    except Exception as exc:
        log.info("console: plain input (%s: %s)", type(exc).__name__, exc)
    return PlainTerminal(con).start()


class _Colors(logging.Formatter):
    CODES = ((logging.ERROR, "\x1b[31m"), (logging.WARNING, "\x1b[33m"), (logging.INFO, ""), (0, "\x1b[2m"))

    def __init__(self, inner: logging.Formatter | None) -> None:
        super().__init__()
        self.inner = inner or logging.Formatter()

    def format(self, record: logging.LogRecord) -> str:
        text = self.inner.format(record)
        code = next(c for level, c in self.CODES if record.levelno >= level)
        return f"{code}{text}\x1b[0m" if code else text


class PromptTerminal:
    def __init__(self, con: Console, history_file: str) -> None:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.completion import Completer, Completion
        from prompt_toolkit.history import FileHistory, InMemoryHistory

        class Words(Completer):
            def get_completions(self, document, complete_event):
                words, word = candidates(document.text_before_cursor)
                for w in words:
                    yield Completion(w, start_position=-len(word))

        class History(FileHistory):
            def store_string(self, string: str) -> None:
                first = string.split(" ", 1)[0].lower()
                if first not in PRIVATE and ALIASES.get(first, first) not in PRIVATE:
                    super().store_string(string)

        try:
            Path(history_file).parent.mkdir(parents=True, exist_ok=True)
            history = History(history_file)
        except OSError:
            history = InMemoryHistory()
        self.con = con
        self.task: asyncio.Task | None = None
        self.session = PromptSession(history=history, completer=Words(), bottom_toolbar=self.toolbar,
                                     refresh_interval=2.0)

    def toolbar(self) -> str:
        from .system import status_line
        try:
            return f" {status_line(self.con)}  ·  Tab completes, 'help' lists commands, 'stop' or Ctrl+C quits"
        except Exception:
            return ""

    def start(self) -> "PromptTerminal":
        self.task = asyncio.get_running_loop().create_task(self.run(), name="console-prompt")
        return self

    def close(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()

    async def run(self) -> None:
        from prompt_toolkit.patch_stdout import patch_stdout
        with patch_stdout(raw=True):
            moved = []
            for h in logging.getLogger().handlers:
                if getattr(h, "stream", None) in (sys.__stderr__, sys.__stdout__):
                    moved.append((h, h.setStream(sys.stderr), h.formatter))
                    h.setFormatter(_Colors(h.formatter))
            log.info("console: type commands here (Tab completes, 'help' lists them, 'stop' shuts down)")
            try:
                while True:
                    try:
                        line = await self.session.prompt_async(PROMPT)
                    except (KeyboardInterrupt, EOFError):
                        print("stopping the server")
                        request_stop(self.con)
                        return
                    out = await run_line(self.con, line)
                    if out:
                        print(out)
            finally:
                for h, stream, fmt in moved:
                    h.setStream(stream)
                    h.setFormatter(fmt)


class PlainTerminal:
    def __init__(self, con: Console) -> None:
        self.con = con
        self.loop = asyncio.get_running_loop()

    def start(self) -> "PlainTerminal":
        threading.Thread(target=self._read, name="console-stdin", daemon=True).start()
        log.info("console: type commands here ('help' lists them, 'stop' shuts down)")
        return self

    def close(self) -> None:
        pass

    def _read(self) -> None:
        while True:
            try:
                line = sys.stdin.readline()
            except (OSError, ValueError):
                return
            if not line:
                return
            try:
                out = asyncio.run_coroutine_threadsafe(run_line(self.con, line), self.loop).result()
            except RuntimeError:
                return
            if out:
                print(out, flush=True)
