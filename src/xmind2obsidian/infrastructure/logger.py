"""Logging setup for the CLI and the batch runner."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ..core.errors import InvalidInputError

LOGGER_NAME = "xmind2obsidian"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"
_TAG = "_xmind2obsidian_handler"
_MAX_BYTES = 5 * 1024 * 1024
_BACKUP_COUNT = 3


def make_streams_resilient() -> None:
    """Keep Chinese console output from crashing on a legacy codepage.

    A cp1252 / cp437 console (an English Windows host, a CI runner, a redirected
    pipe) cannot encode the Chinese status lines, and ``print`` would raise
    ``UnicodeEncodeError`` after the work has already been done. Replacing the
    unencodable characters keeps the exit code and the report intact; UTF-8 and
    cp936 terminals are unaffected.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except (OSError, ValueError):
            continue


def terminal_safe(value: object) -> str:
    text = str(value)
    escaped: list[str] = []
    for char in text:
        if char == "\n":
            escaped.append(r"\n")
        elif char == "\r":
            escaped.append(r"\r")
        elif char == "\t":
            escaped.append(r"\t")
        elif ord(char) < 32 or 127 <= ord(char) <= 159:
            escaped.append(f"\\x{ord(char):02x}")
        else:
            escaped.append(char)
    return "".join(escaped)


class _ControlCharacterFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = terminal_safe(record.getMessage())
        record.args = ()
        return True


class _SafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if record.exc_info:
            record.exc_text = terminal_safe(self.formatException(record.exc_info))
        return super().format(record)


def get_logger(name: str | None = None) -> logging.Logger:
    return logging.getLogger(LOGGER_NAME if not name else f"{LOGGER_NAME}.{name}")


def configure_logging(
    *,
    log_file: str | Path | None = None,
    level: str | int = "INFO",
    quiet: bool = False,
) -> logging.Logger:
    """Attach (and replace) console / file handlers idempotently."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(_coerce_level(level))
    logger.propagate = False

    for handler in list(logger.handlers):
        if getattr(handler, _TAG, False):
            logger.removeHandler(handler)
            handler.close()

    formatter = _SafeFormatter(_FORMAT, datefmt=_DATEFMT)
    control_filter = _ControlCharacterFilter()

    if not quiet:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        console.addFilter(control_filter)
        setattr(console, _TAG, True)
        logger.addHandler(console)

    if log_file is not None:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            path,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(control_filter)
        setattr(file_handler, _TAG, True)
        logger.addHandler(file_handler)

    if not logger.handlers:
        logger.addHandler(logging.NullHandler())

    return logger


def _coerce_level(level: str | int) -> int:
    if isinstance(level, int):
        return level
    value = logging.getLevelName(str(level).upper())
    if isinstance(value, int):
        return value
    raise InvalidInputError(f"未知日志级别：{level!r}（可选 DEBUG / INFO / WARNING / ERROR）")
