"""Shared exporter types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field

from ..core.graph_builder import Graph
from ..core.models import XMindDocument
from ..core.options import ConvertOptions


@dataclass(slots=True)
class RenderResult:
    text: str
    warnings: list[str] = field(default_factory=list)


class Exporter(ABC):
    """Renders an IR document (plus its prepared graphs) into one output format."""

    name: str = "base"
    extension: str = ""

    def __init__(self, options: ConvertOptions | None = None) -> None:
        self.options = options or ConvertOptions()

    @abstractmethod
    def render(
        self,
        document: XMindDocument,
        source_name: str,
        sheet_graphs: Mapping[str, list[Graph]] | None = None,
    ) -> RenderResult:
        """Return the rendered payload and any warnings raised while rendering."""
