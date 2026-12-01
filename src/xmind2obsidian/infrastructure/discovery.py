"""Discovery of .xmind inputs (single file, directory, recursive)."""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path

from ..core.errors import InputNotFoundError, InvalidInputError

XMind_SUFFIX = ".xmind"
#: macOS resource forks and Office lock files carry the .xmind suffix but are
#: not archives; converting them only produces noise ("file is not a zip").
_IGNORED_PREFIXES = ("._", "~$")
_IGNORED_DIRS = {"__MACOSX"}


def _is_noise(file: Path, root: Path | None = None) -> bool:
    """True for macOS resource forks, Office lock files and ``__MACOSX`` copies.

    When ``root`` is given, only the part below it counts: testing the absolute
    path dropped *every* file when the input directory itself lived under
    ``__MACOSX`` (a map unzipped there converted to nothing at all).
    """
    name = file.name
    if name.startswith(_IGNORED_PREFIXES):
        return True
    parts = file.parts
    if root is not None:
        with suppress(ValueError):
            parts = file.relative_to(root).parts
    return any(part in _IGNORED_DIRS for part in parts)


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
        (
            file
            for file in candidates
            if file.is_file() and file.suffix.lower() == XMind_SUFFIX and not _is_noise(file, path)
        ),
        key=lambda item: item.relative_to(path).as_posix().casefold(),
    )
    return found
