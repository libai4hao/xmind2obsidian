"""Discovery of .xmind inputs (single file, directory, recursive)."""

from __future__ import annotations

from pathlib import Path

from ..core.errors import InputNotFoundError, InvalidInputError

XMind_SUFFIX = ".xmind"


def discover_xmind_files(input_path: str | Path, *, recursive: bool = False) -> list[Path]:
    """Return the .xmind files to convert, in a stable order.

    A directory input is never written to, and symlinked cycles are not followed
    beyond :meth:`Path.rglob`'s built-in behaviour.
    """
    path = Path(input_path)
    if not path.exists():
        raise InputNotFoundError(f"输入路径不存在：{path}")

    if path.is_file():
        if path.suffix.lower() != XMind_SUFFIX:
            raise InvalidInputError(f"输入文件不是 .xmind：{path.name}")
        return [path]

    candidates = path.rglob("*") if recursive else path.glob("*")
    found = sorted(
        (file for file in candidates if file.is_file() and file.suffix.lower() == XMind_SUFFIX),
        key=lambda item: item.relative_to(path).as_posix().casefold(),
    )
    return found
