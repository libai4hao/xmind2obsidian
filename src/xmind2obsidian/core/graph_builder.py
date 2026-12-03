"""Build a renderable graph (nodes, edges, shapes) from the IR.

``tree`` mode reproduces the mind-map hierarchy one-to-one. ``flow`` mode
additionally merges explicit condition topics (是 / 否 / yes / no ...) into
labelled edges, but only underneath nodes already classified as decisions.
"""

from __future__ import annotations

from collections.abc import Callable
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
    #: True when the block cannot be split any further and is too large for Mermaid
    fallback: bool = False
    fallback_reason: str = ""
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
            # Every block keeps the path from the central topic down to its own
            # branch root: a block split three levels deep would otherwise lose
            # the intermediate topics, and the structure check would flag them
            # as missing.
            scope = self._collect_ancestors(sheet, branch_root)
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
            # A relationship endpoint is never merged into a condition label (see
            # ``_collect_merged``), so an absent endpoint here means it is simply
            # outside this block: cross-block links are reported once per sheet.
            if (
                relationship.source_id not in mermaid_ids
                or relationship.target_id not in mermaid_ids
            ):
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
    def _collect_ancestors(sheet: Sheet, node_id: str) -> set[str]:
        """``node_id`` plus its ancestors, up to and including the sheet root."""
        path: set[str] = set()
        current: str | None = node_id
        while current and current not in path:
            node = sheet.nodes.get(current)
            if node is None:
                break
            path.add(current)
            current = node.parent_id
        path.add(sheet.root_id)
        return path

    @staticmethod
    def _collect_subtree(sheet: Sheet, node_id: str, bucket: set[str]) -> None:
        seen: set[str] = set()
        stack = [node_id]
        while stack:
            current = stack.pop()
            if current in seen or current not in sheet.nodes:
                continue
            seen.add(current)
            bucket.add(current)
            stack.extend(sheet.nodes[current].children)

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


def _subtree_sizes(sheet: Sheet) -> dict[str, int]:
    """Number of nodes below each node (the node itself excluded), in one pass.

    ``_plan_block`` needs this number at every split level. Recomputing it per
    level made split planning quadratic on a single long chain (a 5000-node
    chain spent ~2.4s of an ~18s run here); one post-order walk over the sheet
    answers every later query in O(1).
    """
    sizes: dict[str, int] = {}
    on_stack: set[str] = set()
    # (node, expanded) frames: the explicit stack keeps a 5000-level map from
    # hitting the interpreter recursion limit.
    stack: list[tuple[str, bool]] = [(sheet.root_id, False)]
    while stack:
        node_id, expanded = stack.pop()
        if expanded:
            on_stack.discard(node_id)
            total = 0
            for child_id in sheet.nodes[node_id].children:
                if child_id in sheet.nodes:
                    total += 1 + sizes.get(child_id, 0)
            sizes[node_id] = total
            continue
        node = sheet.nodes.get(node_id)
        if node is None or node_id in sizes or node_id in on_stack:
            continue
        on_stack.add(node_id)
        stack.append((node_id, True))
        for child_id in reversed(node.children):
            if child_id in sheet.nodes and child_id not in sizes:
                stack.append((child_id, False))
    return sizes


def estimate_text_size(graph: Graph) -> int:
    """Rough rendered size, used when no renderer is injected.

    The real gate belongs on the rendered text (see :func:`build_sheet_graphs`
    and the renderer injected by the application layer); this estimate is only
    the fallback for library callers that build graphs directly.
    """
    per_node = sum(len(node.label) + 24 for node in graph.nodes)
    per_edge = sum(len(edge.label or "") + 24 for edge in graph.edges)
    return per_node + per_edge + 32


def _budget_violations(
    graph: Graph, options: ConvertOptions, measure: Callable[[Graph], int]
) -> list[str]:
    """Human-readable list of Mermaid limits this block exceeds (empty = fits)."""
    violations: list[str] = []
    if graph.node_count > options.max_nodes_per_graph:
        violations.append(f"{graph.node_count} 个节点（上限 {options.max_nodes_per_graph}）")
    if graph.edge_count > options.max_edges_per_graph:
        violations.append(f"{graph.edge_count} 条边（上限 {options.max_edges_per_graph}）")
    chars = measure(graph)
    if chars > options.max_chars_per_graph:
        violations.append(f"{chars} 个字符（上限 {options.max_chars_per_graph}）")
    return violations


def build_sheet_graphs(
    sheet: Sheet,
    options: ConvertOptions,
    *,
    measure_chars: Callable[[Graph], int] | None = None,
) -> list[Graph]:
    """Build the blocks of one sheet, splitting until every block fits Mermaid.

    A sheet that is too large is split by branch, recursively: a top-level
    branch that is still too big is split by *its* branches, and so on. A block
    that cannot be split any further (a single long chain) is marked
    ``fallback`` and exported as a nested Markdown list, because a Mermaid
    diagram past ``maxEdges`` / ``maxTextSize`` is not rendered at all.

    ``measure_chars`` lets the caller measure the real rendered text; the
    default is a conservative estimate.
    """
    measure = measure_chars or estimate_text_size
    engine = RuleEngine(options.rules)
    builder = GraphBuilder(
        rules=engine,
        direction=options.direction,
        mode=options.mode,
        empty_title_label=options.empty_title_label,
    )

    if not options.split_large_sheets:
        graph = builder.build(sheet, id_start=1)
        violations = _budget_violations(graph, options, measure)
        if violations:
            graph.warnings.append(
                f"Sheet「{sheet.title}」"
                + "、".join(violations)
                + "，已按 split_large_sheets=false "
                "输出单图，Obsidian 可能无法渲染该代码块"
            )
        return [graph]

    blocks: list[Graph] = []
    cursor = [1]
    _plan_block(
        sheet,
        builder,
        options,
        measure,
        sheet.root_id,
        "",
        blocks,
        cursor,
        _subtree_sizes(sheet),
    )

    _warn_unrepresented_relationships(sheet, blocks)
    return blocks


def _plan_block(
    sheet: Sheet,
    builder: GraphBuilder,
    options: ConvertOptions,
    measure: Callable[[Graph], int],
    block_root: str,
    block_title: str,
    blocks: list[Graph],
    cursor: list[int],
    subtree_sizes: dict[str, int],
) -> None:
    """Emit the blocks of ``block_root``'s subtree, splitting while they are too big.

    Iterative on purpose: a 1500-level map is a valid input and walking it down
    one branch at a time must not add a Python frame per level.
    """
    pending: list[tuple[str, str]] = [(block_root, block_title)]
    while pending:
        current_root, current_title = pending.pop()
        node = sheet.nodes.get(current_root)
        if node is None:
            continue
        children = [child_id for child_id in node.children if child_id in sheet.nodes]
        # ``build`` renders the branch *plus* its whole ancestor path, so what has
        # to fit is prefix + branch, not the branch alone. Judging only the branch
        # made every level of a long chain look affordable: each level rebuilt the
        # previous ones, failed on the node badge and descended, which is what made
        # a single chain quadratic. Along one chain prefix+1+subtree is constant,
        # so this projection decides the whole walk in one step.
        # It is deliberately an upper bound: condition nodes that end up merged
        # into edge labels are still counted, which can over-estimate a block by
        # a node or two and split once more than strictly needed. Under-counting
        # would emit an over-budget block, so the cheap safe side wins.
        projected_nodes = node.depth + 1 + subtree_sizes.get(current_root, 0)
        over_nodes = projected_nodes > options.max_nodes_per_graph

        # Cheap pre-check: the node budget can be judged without building
        # anything, which keeps a 10k-node map from being built at every level.
        if over_nodes and len(children) > 1:
            pending.extend((child, sheet.nodes[child].title) for child in reversed(children))
            continue
        if over_nodes and len(children) == 1:
            # A single child is not a split point; walk down to where the map
            # actually branches (or to a leaf, which will degrade).
            pending.append((children[0], current_title))
            continue

        graph = builder.build(
            sheet,
            branch_root=None if current_root == sheet.root_id else current_root,
            id_start=cursor[0],
            block_title=current_title,
        )

        violations = _budget_violations(graph, options, measure)
        if not violations:
            cursor[0] += graph.node_count
            blocks.append(graph)
            continue
        if len(children) == 1:
            # The edge / character budget is blown even though the node budget
            # was fine: split one level deeper rather than emit a diagram
            # Obsidian would drop.
            pending.append((children[0], current_title))
            continue
        if len(children) > 1:
            pending.extend((child, sheet.nodes[child].title) for child in reversed(children))
            continue

        cursor[0] += graph.node_count
        label = current_title or sheet.title
        graph.fallback = True
        graph.fallback_reason = "、".join(violations)
        graph.warnings.append(
            f"「{label}」" + "、".join(violations) + "，且没有可继续拆分的同级分支，"
            "已降级为嵌套列表（该块不生成 Mermaid 图）"
        )
        blocks.append(graph)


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
