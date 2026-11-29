"""Escaping helpers for Mermaid syntax.

The single most common failure of naive converters is a label that contains
``"``, ``<``, ``&`` or a newline: Mermaid then renders nothing, or something
different from the original text. Node ids are generated separately (``N0001``)
so Chinese titles, duplicated titles and reserved words never leak into ids.
"""

from __future__ import annotations

import re

#: Mermaid understands the same entities as HTML for quoted label text.
#: A raw backtick would open Mermaid's "markdown string" mode (and break the
#: parse when unbalanced), so it becomes the numeric entity ``#96;``.
_ENTITY_MAP = {
    '"': "#quot;",
    "#": "#35;",
    "<": "#lt;",
    ">": "#gt;",
    "&": "#amp;",
    "`": "#96;",
}

_NEWLINE_TOKEN = "<br/>"
_SPACE_RUN = re.compile(r"[ \t]{2,}")


class MermaidEscaper:
    """Stateless label / id / heading helpers."""

    @staticmethod
    def generate_node_id(index: int) -> str:
        """Deterministic, collision-free Mermaid id (never derived from the title)."""
        return f"N{index:04d}"

    @classmethod
    def escape_label(cls, text: str | None, *, fallback: str = "（无标题）") -> str:
        """Escape one quoted node label.

        Order matters: entity characters are escaped before newlines are turned
        into ``<br/>`` so the generated tag is not escaped a second time.
        """
        value = cls._normalise_text(text)
        if not value:
            return fallback
        value = "".join(_ENTITY_MAP.get(char, char) for char in value)
        return value.replace("\n", _NEWLINE_TOKEN)

    @classmethod
    def escape_edge_label(cls, text: str | None) -> str | None:
        """Escape a ``|...|`` edge label; ``|`` itself would close the label."""
        value = cls._normalise_text(text)
        if not value:
            return None
        value = "".join(_ENTITY_MAP.get(char, char) for char in value)
        value = value.replace("|", "#124;").replace("\n", " ")
        return value

    @staticmethod
    def escape_comment(text: str | None) -> str:
        """Sanitise a ``%%`` comment body (Mermaid comments end at the newline)."""
        return " ".join((text or "").split())

    @staticmethod
    def _normalise_text(text: str | None) -> str:
        value = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not value:
            return ""
        return _SPACE_RUN.sub(" ", value)
