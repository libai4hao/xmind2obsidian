"""Build a renderable graph (nodes, edges, shapes) from the IR.

``tree`` mode reproduces the mind-map hierarchy one-to-one. ``flow`` mode
additionally merges explicit condition topics (是 / 否 / yes / no ...) into
labelled edges, but only underneath nodes already classified as decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .mermaid_escaper import MermaidEscaper
from .models import SHAPE_BY_NODE_TYPE, NodeType, Sheet
from .options import ConvertOptions
from .rule_engine import RuleEngine


@dataclass(slots=True)
class GraphNode:
    id: str
    internal_id: str
    source_id: str | None
    label: str
    node_type: NodeType
    shape: str
    depth: int
    notes: str | None = None
    labels: list[str] = field(default_factory=list)
    markers: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GraphEdge:
    source: str
    target: str
    label: str | None = None
    style: str = "solid"  # solid | dashed


@dataclass(slots=True)
class Graph:
    sheet_id: str
    sheet_title: str
    block_title: str
    direction: str
    nodes: list[GraphNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)
    #: internal ids that exist in the sheet but are intentionally rendered as edge labels
    merged_ids: set[str] = field(default_factory=set)
    #: internal ids this graph is responsible for before condition merging
    scope_ids: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)

    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def edge_count(self) -> int:
        return len(self.edges)


class GraphBuilder:
    def __init__(
        self,
        *,
        rules: RuleEngine | None = None,
        direction: str = "TD",
        mode: str = "tree",
        empty_title_label: str = "（无标题）",
    ) -> None:
        self.rules = rules or RuleEngine()
        self.direction = direction
        self.mode = mode
        self.empty_title_label = empty_title_label

    # ------------------------------------------------------------------ public
    def build(
        self,
        sheet: Sheet,
        *,
        branch_root: str | None = None,
        id_start: int = 1,
        block_title: str = "",
    ) -> Graph:
        if branch_root is None:
            scope = set(sheet.nodes)
        else:
            if branch_root not in sheet.nodes:
                raise KeyError(f"分支根节点不存在：{branch_root}")
            scope = {sheet.root_id}
            self._collect_subtree(sheet, branch_root, scope)

        merged = self._collect_merged(sheet, scope)

        ordered: list[str] = []
        stack = [sheet.root_id]
        seen: set[str] = set()
        while stack:
            node_id = stack.pop()
            node = sheet.nodes.get(node_id)
            if node is None or node_id not in scope or node_id in seen:
                continue
            seen.add(node_id)
            if node_id not in merged:
                ordered.append(node_id)
            stack.extend(child_id for child_id in reversed(node.children) if child_id in scope)

        graph = Graph(
            sheet_id=sheet.id,
            sheet_title=sheet.title,
            block_title=block_title,
            direction=self.direction,
            merged_ids=set(merged),
            scope_ids=set(scope),
        )

        mermaid_ids = {
            node_id: MermaidEscaper.generate_node_id(id_start + offset)
            for offset, node_id in enumerate(ordered)
        }

        for node_id in ordered:
            node = sheet.nodes[node_id]
            node_type = node.node_type
            graph.nodes.append(
                GraphNode(
                    id=mermaid_ids[node_id],
                    internal_id=node_id,
                    source_id=node.source_id,
                    label=MermaidEscaper.escape_label(node.title, fallback=self.empty_title_label),
                    node_type=node_type,
                    shape=SHAPE_BY_NODE_TYPE.get(node_type, "rect"),
                    depth=node.depth,
                    notes=node.notes,
                    labels=list(node.labels),
                    markers=list(node.markers),
                )
            )

        for node_id in ordered:
            node = sheet.nodes[node_id]
            for child_id in node.children:
                if child_id in merged:
                    condition = sheet.nodes[child_id]
                    label = MermaidEscaper.escape_edge_label(condition.title)
                    for target_id in expand_condition_targets(sheet, child_id, scope, merged):
                        graph.edges.append(
                            GraphEdge(
                                source=mermaid_ids[node_id],
                                target=mermaid_ids[target_id],
                                label=label,
                                style="solid",
                            )
                        )
                elif child_id in mermaid_ids:
                    graph.edges.append(
                        GraphEdge(source=mermaid_ids[node_id], target=mermaid_ids[child_id])
                    )

        for relationship in sheet.relationships:
            if (
                relationship.source_id not in mermaid_ids
                or relationship.target_id not in mermaid_ids
            ):
                if relationship.source_id in merged or relationship.target_id in merged:
                    graph.warnings.append(
                        f"关联关系 {relationship.id} 的端点已被合并为条件标签，未绘制虚线"
                    )
                continue
            graph.edges.append(
                GraphEdge(
                    source=mermaid_ids[relationship.source_id],
                    target=mermaid_ids[relationship.target_id],
                    label=MermaidEscaper.escape_edge_label(relationship.title),
                    style="dashed",
                )
            )

        return graph

    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _collect_subtree(sheet: Sheet, node_id: str, bucket: set[str]) -> None:
        stack = [node_id]
        while stack:
            current = stack.pop()
            if current in bucket:
                continue
            bucket.add(current)
            node = sheet.nodes.get(current)
            if node is None:
                continue
            stack.extend(node.children)

    def _collect_merged(self, sheet: Sheet, scope: set[str]) -> set[str]:
        if self.mode != "flow":
            return set()
        merged: set[str] = set()
        relationship_endpoints = {
            endpoint
            for relationship in sheet.relationships
            for endpoint in (relationship.source_id, relationship.target_id)
        }
        for node in sheet.nodes.values():
            if node.id not in scope or node.node_type is not NodeType.DECISION:
                continue
            for child_id in node.children:
                child = sheet.nodes.get(child_id)
                if child is None or child.id not in scope:
                    continue
                if not self.rules.is_condition_label(child.title):
                    continue
                if child.id in relationship_endpoints:
                    continue
                if child.children and all(grand in scope for grand in child.children):
                    merged.add(child.id)
                elif child.children:
                    # only possible on a partially cut branch graph: keep it visible
                    continue
        return merged


def expand_condition_targets(
    sheet: Sheet,
    node_id: str,
    scope: set[str],
    merged: set[str],
) -> list[str]:
    targets: list[str] = []
    node = sheet.nodes.get(node_id)
    if node is None:
        return targets
    seen: set[str] = set()
    stack = [child_id for child_id in reversed(node.children) if child_id in scope]
    while stack:
        child_id = stack.pop()
        if child_id in seen:
            continue
        seen.add(child_id)
        if child_id in merged:
            branch = sheet.nodes.get(child_id)
            if branch is not None:
                stack.extend(grand for grand in reversed(branch.children) if grand in scope)
        else:
            targets.append(child_id)
    return targets


def build_sheet_graphs(sheet: Sheet, options: ConvertOptions) -> list[Graph]:
    """Build one graph per sheet, or one graph per top-level branch when huge."""
    engine = RuleEngine(options.rules)
    builder = GraphBuilder(
        rules=engine,
        direction=options.direction,
        mode=options.mode,
        empty_title_label=options.empty_title_label,
    )

    total = sheet.node_count
    root = sheet.nodes.get(sheet.root_id)
    branches = [child_id for child_id in (root.children if root else []) if child_id in sheet.nodes]

    if options.split_large_sheets and total > options.max_nodes_per_graph and len(branches) > 1:
        graphs: list[Graph] = []
        next_id = 1
        for branch_id in branches:
            branch_title = sheet.nodes[branch_id].title
            graph = builder.build(
                sheet, branch_root=branch_id, id_start=next_id, block_title=branch_title
            )
            next_id += graph.node_count
            if graph.node_count > options.max_nodes_per_graph:
                graph.warnings.append(
                    f"分支「{branch_title}」仍有 {graph.node_count} 个节点，超过阈值"
                )
            graphs.append(graph)
        _warn_unrepresented_relationships(sheet, graphs)
        return graphs

    graph = builder.build(sheet, id_start=1)
    if total > options.max_nodes_per_graph:
        graph.warnings.append(
            f"Sheet「{sheet.title}」有 {total} 个节点，超过阈值 "
            f"{options.max_nodes_per_graph}，但顶层分支不足，未拆分"
        )
    return [graph]


def _warn_unrepresented_relationships(sheet: Sheet, graphs: list[Graph]) -> None:
    """Warn once when a relationship crosses split branches and cannot be drawn."""
    if len(graphs) <= 1:
        return
    merged = {merged_id for graph in graphs for merged_id in graph.merged_ids}
    for relationship in sheet.relationships:
        if relationship.source_id in merged or relationship.target_id in merged:
            # GraphBuilder already reports endpoints merged into condition labels.
            continue
        if any(
            relationship.source_id in graph.scope_ids and relationship.target_id in graph.scope_ids
            for graph in graphs
        ):
            continue
        title = relationship.title or "（无标题）"
        graphs[0].warnings.append(
            f"关联关系 {relationship.id} 跨图表分块，未绘制：{title}"
            f"（{relationship.source_xmind_id} → {relationship.target_xmind_id}）"
        )
