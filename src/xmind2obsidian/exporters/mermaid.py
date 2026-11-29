"""Mermaid ``flowchart`` renderer.

Shapes are chosen from the semantic node type, never from tree position: a leaf
is not automatically an "end" and the root is not automatically a "start" unless
the rules say so.
"""

from __future__ import annotations

from ..core.errors import InvalidInputError
from ..core.graph_builder import Graph, GraphEdge, GraphNode
from ..core.mermaid_escaper import MermaidEscaper
from ..core.options import VALID_DIRECTIONS

#: Mermaid shape wrappers per shape token, e.g. ``N0001["text"]``.
SHAPE_WRAPPERS: dict[str, tuple[str, str]] = {
    "rect": ('["', '"]'),
    "diamond": ('{"', '"}'),
    "stadium": ('(["', '"])'),
    "parallelogram": ('[/"', '"/]'),
    "cylinder": ('[("', '")]'),
}


class MermaidRenderer:
    def render(self, graph: Graph) -> str:
        if graph.direction not in VALID_DIRECTIONS:
            raise InvalidInputError(f"不支持的图方向：{graph.direction!r}")

        lines: list[str] = [f"flowchart {graph.direction}"]
        lines.append(f"    {self._comment(graph)}")
        lines.append("")

        for node in graph.nodes:
            lines.append(f"    {self._node_statement(node)}")

        if graph.nodes and graph.edges:
            lines.append("")
        for edge in graph.edges:
            lines.append(self._edge_statement(edge))

        return "\n".join(lines)

    # ------------------------------------------------------------------ pieces
    @staticmethod
    def _comment(graph: Graph) -> str:
        parts = [f"sheet: {MermaidEscaper.escape_comment(graph.sheet_title)}"]
        if graph.block_title:
            parts.append(f"block: {MermaidEscaper.escape_comment(graph.block_title)}")
        parts.append(f"nodes: {graph.node_count}")
        parts.append(f"edges: {graph.edge_count}")
        return "%% " + " | ".join(parts)

    @staticmethod
    def _node_statement(node: GraphNode) -> str:
        try:
            opening, closing = SHAPE_WRAPPERS[node.shape]
        except KeyError as exc:  # pragma: no cover - defensive
            raise InvalidInputError(f"未知节点形状：{node.shape!r}") from exc
        return f"{node.id}{opening}{node.label}{closing}"

    @staticmethod
    def _edge_statement(edge: GraphEdge) -> str:
        arrow = "-.->" if edge.style == "dashed" else "-->"
        if edge.label:
            # Quoted form: unquoted ``|...|`` breaks on ``(``, ``)``, ``{``, ``}``
            # (Mermaid 11 reports a parse error), and quotes are the documented
            # way to carry special characters.
            return f'    {edge.source} {arrow}|"{edge.label}"| {edge.target}'
        return f"    {edge.source} {arrow} {edge.target}"
