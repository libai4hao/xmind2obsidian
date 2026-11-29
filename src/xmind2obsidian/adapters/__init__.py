"""Parser facade: pick an adapter and return a :class:`RawDocument`."""

from __future__ import annotations

from pathlib import Path

from ..core.errors import CorruptedFileError, ParseError, UnsupportedFormatError
from .archive import detect_format, inspect_archive
from .base import RawDocument, RawRelationship, RawSheet, RawTopic, XMindParserAdapter
from .xmind_legacy import XMindLegacyAdapter
from .xmind_zen import XMindZenAdapter
from .xmindparser_adapter import XMindParserLibAdapter

__all__ = [
    "RawDocument",
    "RawRelationship",
    "RawSheet",
    "RawTopic",
    "XMindParserAdapter",
    "XMindLegacyAdapter",
    "XMindZenAdapter",
    "XMindParserLibAdapter",
    "detect_format",
    "inspect_archive",
    "parse_xmind",
]


def _parse_with_builtin(file_path: Path) -> RawDocument:
    info = inspect_archive(file_path)
    if info.has_content_xml:
        return XMindLegacyAdapter().parse(file_path)
    return XMindZenAdapter().parse(file_path)


def parse_xmind(file_path: str | Path, *, backend: str = "auto") -> RawDocument:
    """Parse one .xmind file.

    ``backend="builtin"`` uses the dependency-free readers, ``"xmindparser"``
    delegates to the optional library, ``"auto"`` tries built-in first and only
    falls back when the library is installed and the built-in reader cannot read
    the container.
    """
    path = Path(file_path)

    if backend == "xmindparser":
        return XMindParserLibAdapter().parse(path)
    if backend == "builtin":
        return _parse_with_builtin(path)

    try:
        return _parse_with_builtin(path)
    except (UnsupportedFormatError, ParseError, CorruptedFileError) as exc:
        if not getattr(exc, "fallback_allowed", False):
            raise
        lib = XMindParserLibAdapter()
        if not lib.available():
            raise
        return lib.parse(path)
