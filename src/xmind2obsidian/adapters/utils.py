"""Shared helpers for the built-in adapters."""

from __future__ import annotations

import html
import re

_TAG_RE = re.compile(r"<[^>]+>")
_BREAK_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)


def html_to_text(value: str | None) -> str | None:
    """Best-effort rich-text -> plain text (XMind stores HTML notes)."""
    if not value:
        return None
    text = _BREAK_RE.sub("\n", value)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text).strip()
    return text or None
