"""Safe file output: Windows-safe names, collision suffixes, atomic replace."""

from __future__ import annotations

import os
import re
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from ..core.errors import OutputWriteError

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
#: Characters Obsidian's own links cannot carry: ``#`` starts a heading anchor,
#: ``^`` a block reference, and ``[`` / ``]`` terminate the ``[[...]]`` pair, so
#: ``C# [notes] ^ref.md`` could never be linked from another note. They are
#: mapped to full-width lookalikes to keep the title readable (``|`` is already
#: dropped above as a Windows-invalid character).
_OBSIDIAN_UNSAFE = str.maketrans({"#": "＃", "^": "＾", "[": "［", "]": "］"})
_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CLOCK$",
    "CONIN$",
    "CONOUT$",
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
    # Windows documents the superscript variants as reserved too, and they are
    # distinct code points from ``COM1`` / ``LPT1`` (U+00B9 / U+00B2 / U+00B3).
    "COM\u00b9",
    "COM\u00b2",
    "COM\u00b3",
    "LPT\u00b9",
    "LPT\u00b2",
    "LPT\u00b3",
}
_MAX_STEM = 90
_MAX_STEM_BYTES = 110
_MAX_STEM_UTF16_UNITS = 110
#: ext4 / APFS cap a single name at 255 bytes; leave room for the ``(999)`` that
#: the collision allocator may append.
_MAX_NAME_BYTES = 200


def _truncate_component(value: str, max_length: int) -> str:
    value = value[:max_length]
    while value and (
        len(value.encode("utf-8")) > _MAX_STEM_BYTES
        or len(value.encode("utf-16-le")) // 2 > _MAX_STEM_UTF16_UNITS
    ):
        value = value[:-1]
    return value.rstrip(" .")


def sanitize_filename(name: str, *, fallback: str = "未命名", max_length: int = _MAX_STEM) -> str:
    """Make a sheet / file title safe on Windows, macOS, Linux and Obsidian."""
    cleaned = (name or "").translate(_OBSIDIAN_UNSAFE)
    cleaned = _INVALID_CHARS.sub(" ", cleaned)
    cleaned = " ".join(cleaned.split()).strip(" .")
    cleaned = _truncate_component(cleaned, max_length)
    if not cleaned:
        cleaned = _truncate_component(fallback, max_length) or "未命名"
    # Windows resolves the device name *before* the first dot, so ``CON.txt`` and
    # ``NUL.tar.gz`` are as unusable as ``CON``. Compare only that part and keep
    # the extension the user actually wrote.
    device_name = cleaned.split(".", 1)[0].strip().upper()
    if device_name in _RESERVED_NAMES:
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


def fit_filename(path: Path, *, max_bytes: int = _MAX_NAME_BYTES) -> Path:
    """Trim the stem until the whole file name fits ``max_bytes`` of UTF-8.

    Every component is already budgeted on its own, but the assembled name is
    ``<stem> - <sheet> - <branch>.mmd``: three budgets stack into ~330 bytes and
    ext4 / APFS refuse anything past 255. The assembled name is what has to fit.
    """
    name = path.name
    if len(name.encode("utf-8")) <= max_bytes:
        return path
    suffix = path.suffix
    budget = max_bytes - len(suffix.encode("utf-8"))
    stem = path.stem
    while stem and len(stem.encode("utf-8")) > budget:
        stem = stem[:-1]
    return path.with_name(f"{stem.rstrip(' .') or '未命名'}{suffix}")


def atomic_write_text(path: str | Path, content: str, *, overwrite: bool = False) -> Path:
    """Write UTF-8 (LF) content via a temp file in the same directory.

    The final rename is atomic on the same volume, so an interrupted run never
    leaves a half-written Markdown file behind. Existing files are preserved
    unless ``overwrite=True``; identical content is left in place, other
    collisions produce a numbered copy.
    """
    target = Path(path)
    if not overwrite and target.is_file():
        with suppress(OSError, UnicodeDecodeError):
            if target.read_bytes().decode("utf-8") == content:
                return target
    staged = stage_text(target, content, overwrite=overwrite)
    commit_staged([staged])
    return staged.target


@dataclass(frozen=True, slots=True)
class StagedOutput:
    """A fully written temp file plus the target it will replace."""

    temp: Path
    target: Path
    reserved: bool = False


def stage_text(path: str | Path, content: str, *, overwrite: bool = False) -> StagedOutput:
    """Write content to a temp file next to ``path``; do not touch ``path`` yet.

    With ``overwrite=False`` the target is also reserved with ``O_EXCL`` so two
    concurrent runs cannot both decide that the same name is free. Call
    :func:`commit_staged` once every output has been staged.
    """
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OutputWriteError(f"无法创建输出目录 {target.parent}：{exc}") from exc

    if not overwrite:
        if target.exists():
            target = unique_path(target)
        for _ in range(1000):
            try:
                _reserve(target)
                break
            except FileExistsError:
                target = unique_path(target)
        else:
            raise OutputWriteError(f"无法为 {target.name} 找到可用的文件名")
        reserved = True
    else:
        reserved = False

    temp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_text(content, encoding="utf-8", newline="\n")
    except (OSError, UnicodeEncodeError) as exc:
        with suppress(OSError):
            temp.unlink(missing_ok=True)
        if reserved:
            with suppress(OSError):
                target.unlink(missing_ok=True)
        raise OutputWriteError(f"写入 {target} 失败：{exc}") from exc
    return StagedOutput(temp=temp, target=target, reserved=reserved)


def _reserve(target: Path) -> None:
    """Create ``target`` exclusively so a concurrent writer cannot take the name."""
    try:
        handle = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise
    except OSError as exc:
        raise OutputWriteError(f"无法创建输出文件 {target}：{exc}") from exc
    os.close(handle)


def commit_staged(staged: list[StagedOutput]) -> list[Path]:
    """Replace every target with its staged content, rolling back on failure.

    Existing files are moved aside first, so a failure halfway through the batch
    restores the previous state instead of leaving a mixture of old and new.
    """
    committed: list[tuple[Path, Path | None]] = []
    for stage in staged:
        if stage.target.is_dir():
            _rollback(committed)
            discard_staged(staged)
            raise OutputWriteError(f"输出路径是目录：{stage.target}")
        backup: Path | None = None
        try:
            # A reserved target is our own empty O_EXCL placeholder: renaming it
            # aside would leave the name free for a concurrent run in that
            # instant, which is exactly what the reservation exists to prevent.
            # Only a pre-existing file needs the move-to-``.bak`` treatment.
            if stage.target.exists() and not stage.reserved:
                backup = stage.target.with_name(f".{stage.target.name}.{os.getpid()}.bak")
                os.replace(stage.target, backup)
            os.replace(stage.temp, stage.target)
        except OSError as exc:
            if backup is not None and backup.exists():
                with suppress(OSError):
                    os.replace(backup, stage.target)
            _rollback(committed)
            discard_staged(staged)
            raise OutputWriteError(f"写入 {stage.target} 失败：{exc}") from exc
        committed.append((stage.target, backup))
    for _, backup in committed:
        if backup is not None:
            with suppress(OSError):
                backup.unlink(missing_ok=True)
    return [target for target, _ in committed]


def _rollback(committed: list[tuple[Path, Path | None]]) -> None:
    for target, backup in reversed(committed):
        with suppress(OSError):
            if backup is not None and backup.exists():
                os.replace(backup, target)
            else:
                target.unlink(missing_ok=True)


def discard_staged(staged: list[StagedOutput]) -> None:
    for stage in staged:
        with suppress(OSError):
            stage.temp.unlink(missing_ok=True)
        if stage.reserved:
            with suppress(OSError):
                stage.target.unlink(missing_ok=True)
