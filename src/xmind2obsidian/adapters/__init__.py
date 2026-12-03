"""Parser facade: pick an adapter and return a :class:`RawDocument`."""

from __future__ import annotations

from pathlib import Path

from ..core.errors import CorruptedFileError, ParseError, UnsupportedFormatError
from .archive import detect_format, inspect_archive
from .base import (
    RawDocument,
    RawRelationship,
    RawSheet,
    RawTopic,
    XMindParserAdapter,
    validate_xmind_input,
)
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
    "validate_xmind_input",
]


def _parse_with_builtin(file_path: Path) -> RawDocument:
    validate_xmind_input(file_path)
    info = inspect_archive(file_path)
    # Newer XMind ships a stub content.xml next to the real content.json, so
    # JSON wins whenever present; XML is only a fallback when JSON cannot parse.
    if info.has_content_json:
        try:
            return XMindZenAdapter().parse(file_path)
        except (UnsupportedFormatError, ParseError) as exc:
            if not info.has_content_xml or not getattr(exc, "fallback_allowed", False):
                raise
            document = XMindLegacyAdapter().parse(file_path)
            document.warnings.append(
                f"content.json 无法解析（{exc}），已回退 content.xml；"
                "若该 XML 只是新版 XMind 的兼容占位，结果可能不完整"
            )
            return document
    return XMindLegacyAdapter().parse(file_path)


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
