"""Structural self-check: the graph must not silently lose or invent nodes."""

from __future__ import annotations

from collections import Counter

from .errors import GraphValidationError
from .graph_builder import Graph, expand_condition_targets
from .mermaid_escaper import MermaidEscaper
from .models import Sheet


def validate_graph(sheet: Sheet, graph: Graph, *, mode: str = "tree") -> list[str]:
    """Return a list of human-readable violations (empty means the graph is sound)."""
    problems: list[str] = []

    node_ids = {node.id for node in graph.nodes}
    if len(node_ids) != len(graph.nodes):
        problems.append("Mermaid 节点 ID 重复")

    internal_to_mermaid = {node.internal_id: node.id for node in graph.nodes}
    materialised = set(internal_to_mermaid)

    lost = graph.scope_ids - materialised - graph.merged_ids
    if lost:
        problems.append("节点丢失：" + ", ".join(sorted(lost)))

    extra = materialised - graph.scope_ids
    if extra:
        problems.append("出现作用域外节点：" + ", ".join(sorted(extra)))

    if mode == "tree" and graph.merged_ids:
        problems.append("tree 模式不应合并条件节点：" + ", ".join(sorted(graph.merged_ids)))

    edge_key = tuple[str, str, str, str | None]
    expected: Counter[edge_key] = Counter()
    kinds: dict[edge_key, str] = {}

    def expect(source: str, target: str, style: str, label: str | None, kind: str) -> None:
        key = (source, target, style, label)
        expected[key] += 1
        kinds[key] = kind

    for node_id in sorted(materialised):
        node = sheet.nodes.get(node_id)
        if node is None:
            problems.append(f"IR 中不存在节点 {node_id}")
            continue
        for child_id in node.children:
            if child_id not in graph.scope_ids:
                continue
            if child_id in graph.merged_ids:
                condition = sheet.nodes.get(child_id)
                label = MermaidEscaper.escape_edge_label(condition.title if condition else "")
                for target_id in expand_condition_targets(
                    sheet, child_id, graph.scope_ids, graph.merged_ids
                ):
                    target = internal_to_mermaid.get(target_id)
                    if target is not None:
                        expect(internal_to_mermaid[node_id], target, "solid", label, "condition")
            elif child_id in materialised:
                expect(
                    internal_to_mermaid[node_id],
                    internal_to_mermaid[child_id],
                    "solid",
                    None,
                    "parent",
                )

    for relationship in sheet.relationships:
        source = internal_to_mermaid.get(relationship.source_id)
        target = internal_to_mermaid.get(relationship.target_id)
        if source is None or target is None:
            # build() never merges a relationship endpoint, so this is normally a
            # cross-block link. Keep the merged case as defence in depth: a graph
            # assembled by hand (or by a future rule change) must fail loudly
            # instead of silently losing the dashed edge.
            if (
                relationship.source_id in graph.merged_ids
                or relationship.target_id in graph.merged_ids
            ):
                problems.append(f"关联关系端点被合并：{relationship.id}")
            continue
        expect(
            source,
            target,
            "dashed",
            MermaidEscaper.escape_edge_label(relationship.title),
            "relationship",
        )

    actual = Counter((edge.source, edge.target, edge.style, edge.label) for edge in graph.edges)
    labels = {"parent": "父子边丢失", "condition": "条件分支丢失", "relationship": "关联关系丢失"}
    for key, count in (expected - actual).items():
        source, target, _style, label = key
        detail = f"（标签 {label or '无标签'}；缺少 {count} 条）"
        problems.append(f"{labels[kinds[key]]}：{source} → {target}{detail}")
    for (source, target, style, label), count in (actual - expected).items():
        detail = f"（{style}；标签 {label or '无标签'}；多出 {count} 条）"
        problems.append(f"出现意外边：{source} → {target}{detail}")

    endpoints = {edge.source for edge in graph.edges} | {edge.target for edge in graph.edges}
    dangling = endpoints - node_ids
    if dangling:
        problems.append("边指向不存在的节点：" + ", ".join(sorted(dangling)))

    return problems


def assert_valid_graph(sheet: Sheet, graph: Graph, *, mode: str = "tree") -> None:
    problems = validate_graph(sheet, graph, mode=mode)
    if problems:
        raise GraphValidationError(f"Sheet「{sheet.title}」结构校验失败：" + "；".join(problems))
