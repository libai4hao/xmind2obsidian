"""Parser-side raw model and the adapter contract.

Adapters only describe what XMind stored; they do not classify, do not invent
ids and do not know anything about Mermaid. That keeps a future parser swap
cheap: implement three methods and return the same dataclasses.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from ..core.errors import InputNotFoundError, InvalidInputError


@dataclass(slots=True)
class RawTopic:
    title: str
    source_id: str | None = None
    children: list[RawTopic] = field(default_factory=list)
    notes: str | None = None
    labels: list[str] = field(default_factory=list)
    markers: list[str] = field(default_factory=list)
    hyperlinks: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RawRelationship:
    source_id: str
    target_id: str
    title: str | None = None
    relationship_type: str | None = None


@dataclass(slots=True)
class RawSheet:
    title: str
    root: RawTopic
    source_id: str | None = None
    relationships: list[RawRelationship] = field(default_factory=list)


@dataclass(slots=True)
class RawDocument:
    source_path: str
    source_format: str
    sheets: list[RawSheet]
    warnings: list[str] = field(default_factory=list)


def validate_xmind_input(file_path: Path) -> None:
    """Reject a path that cannot be an XMind file before opening anything.

    Kept as a module function because the facade needs the same three checks
    *before* it inspects the container: without them a directory was reported as
    "不是 .xmind 文件", which sends the user looking for a typo in the name.
    """
    if not file_path.exists():
        raise InputNotFoundError(f"输入文件不存在：{file_path}")
    if not file_path.is_file():
        raise InvalidInputError(f"输入不是文件：{file_path}")
    if file_path.suffix.lower() != ".xmind":
        raise InvalidInputError(f"不是 .xmind 文件：{file_path}")


class XMindParserAdapter(ABC):
    """Interface every XMind reader must implement."""

    name: ClassVar[str] = "base"

    def validate(self, file_path: Path) -> None:
        validate_xmind_input(file_path)

    @abstractmethod
    def detect_format(self, file_path: Path) -> str | None:
        """Return the container flavour, or ``None`` when this adapter cannot read it."""

    @abstractmethod
    def parse(self, file_path: Path) -> RawDocument:
        """Read the file into :class:`RawDocument`."""
