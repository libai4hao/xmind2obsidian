"""Exception hierarchy used across the converter.

Every recoverable failure mode gets its own type so callers (CLI, batch runner,
library users) can distinguish "this file is broken" from "the input path does
not exist" without parsing error strings.
"""

from __future__ import annotations


class XMind2ObsidianError(Exception):
    """Base class for every error raised by xmind2obsidian."""


class InputNotFoundError(XMind2ObsidianError):
    """The input file or directory does not exist."""


class InvalidInputError(XMind2ObsidianError):
    """The input exists but cannot be used as-is (bad suffix, bad option value)."""


class CorruptedFileError(XMind2ObsidianError):
    """The file is not a readable XMind archive."""

    fallback_allowed = False


class UnsupportedFormatError(XMind2ObsidianError):
    """The archive is readable but uses an unsupported or encrypted layout."""

    fallback_allowed = False


class ParseError(XMind2ObsidianError):
    """The archive layout is known but its content cannot be interpreted."""

    fallback_allowed = True


class UnsafeContentError(ParseError):
    """The archive declares DTD/entities; never hand it to a third-party parser."""

    fallback_allowed = False


class GraphValidationError(XMind2ObsidianError):
    """The rendered graph lost nodes, edges or endpoints compared with the IR."""


class OutputWriteError(XMind2ObsidianError):
    """Writing the generated Markdown / Mermaid / JSON output failed."""
