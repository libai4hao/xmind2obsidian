"""Conversion options shared by the API, the CLI and every exporter."""

from __future__ import annotations

from dataclasses import dataclass, field

from .errors import InvalidInputError
from .rule_engine import RuleSet, clone_rules

VALID_DIRECTIONS: tuple[str, ...] = ("TD", "TB", "LR", "RL", "BT")
VALID_MODES: tuple[str, ...] = ("tree", "flow")
VALID_FORMATS: tuple[str, ...] = ("md", "mmd", "both", "json")
VALID_BACKENDS: tuple[str, ...] = ("auto", "builtin", "xmindparser")

DEFAULT_EMPTY_TITLE = "（无标题）"


@dataclass(slots=True)
class ConvertOptions:
    """Everything that influences a conversion, with safe defaults.

    ``mode="tree"`` keeps the mind-map hierarchy verbatim; ``mode="flow"``
    additionally rewrites explicit decision branches (see README).
    """

    direction: str = "TD"
    mode: str = "tree"
    output_format: str = "md"
    split_sheets: bool = False
    preserve_subdirs: bool = True
    overwrite: bool = False
    recursive: bool = False
    include_id_map: bool = True
    include_timestamp: bool = False
    split_large_sheets: bool = True
    max_nodes_per_graph: int = 300
    #: Mermaid's own defaults are ``maxEdges: 500`` and ``maxTextSize: 50000``;
    #: going past either makes Obsidian refuse to render the block, so the
    #: builder splits (or degrades) before the diagram reaches the note.
    max_edges_per_graph: int = 500
    max_chars_per_graph: int = 50000
    empty_title_label: str = DEFAULT_EMPTY_TITLE
    backend: str = "auto"
    report: bool = True
    rules: RuleSet = field(default_factory=clone_rules)

    def validate(self) -> None:
        if self.direction not in VALID_DIRECTIONS:
            raise InvalidInputError(
                f"不支持的 direction：{self.direction!r}，可选 {', '.join(VALID_DIRECTIONS)}"
            )
        if self.mode not in VALID_MODES:
            raise InvalidInputError(f"不支持的 mode：{self.mode!r}，可选 {', '.join(VALID_MODES)}")
        if self.output_format not in VALID_FORMATS:
            raise InvalidInputError(
                f"不支持的 format：{self.output_format!r}，可选 {', '.join(VALID_FORMATS)}"
            )
        if self.backend not in VALID_BACKENDS:
            raise InvalidInputError(
                f"不支持的 backend：{self.backend!r}，可选 {', '.join(VALID_BACKENDS)}"
            )
        if isinstance(self.max_nodes_per_graph, bool) or not isinstance(
            self.max_nodes_per_graph, int
        ):
            raise InvalidInputError("max_nodes_per_graph 必须是整数")
        if self.max_nodes_per_graph < 1:
            raise InvalidInputError("max_nodes_per_graph 必须大于 0")
        for name in ("max_edges_per_graph", "max_chars_per_graph"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise InvalidInputError(f"{name} 必须是整数")
            if value < 1:
                raise InvalidInputError(f"{name} 必须大于 0")
