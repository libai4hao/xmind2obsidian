"""Safe file output: Windows-safe names, collision suffixes, atomic replace."""

from __future__ import annotations

import os
import re
from contextlib import suppress
from pathlib import Path

from ..core.errors import OutputWriteError

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
}
_MAX_STEM = 90


def sanitize_filename(name: str, *, fallback: str = "未命名", max_length: int = _MAX_STEM) -> str:
    """Make a sheet / file title safe on Windows, macOS and Linux."""
    cleaned = _INVALID_CHARS.sub(" ", name or "")
    cleaned = " ".join(cleaned.split()).strip(" .")
    if not cleaned:
        cleaned = fallback
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    if cleaned.upper() in _RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def unique_path(path: Path, *, start: int = 2, limit: int = 999) -> Path:
    """``note.md`` -> ``note (2).md`` ... without ever touching the original."""
    stem, suffix = path.stem, path.suffix
    for index in range(start, limit + 1):
        candidate = path.with_name(f"{stem} ({index}){suffix}")
        if not candidate.exists():
            return candidate
    raise OutputWriteError(f"无法为 {path.name} 找到可用的文件名")


def atomic_write_text(path: str | Path, content: str, *, overwrite: bool = False) -> Path:
    """Write UTF-8 (LF) content via a temp file in the same directory.

    The final rename is atomic on the same volume, so an interrupted run never
    leaves a half-written Markdown file behind. Existing files are preserved
    unless ``overwrite=True``; when preserved, a numbered copy is produced.
    """
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OutputWriteError(f"无法创建输出目录 {target.parent}：{exc}") from exc

    if target.exists() and not overwrite:
        target = unique_path(target)

    temp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temp, target)
    except OSError as exc:
        with suppress(OSError):
            temp.unlink(missing_ok=True)
        raise OutputWriteError(f"写入 {target} 失败：{exc}") from exc
    return target
