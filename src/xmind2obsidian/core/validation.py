"""Structural self-check: the graph must not silently lose or invent nodes."""

from __future__ import annotations

from .errors import GraphValidationError
from .graph_builder import Graph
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

    pairs = {(edge.source, edge.target) for edge in graph.edges}
    labelled_from = {(edge.source, edge.label) for edge in graph.edges if edge.label is not None}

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
                expected = MermaidEscaper.escape_edge_label(condition.title if condition else "")
                if expected and (internal_to_mermaid[node_id], expected) not in labelled_from:
                    problems.append(f"条件分支丢失：{node_id} → {child_id}")
            elif (
                child_id in materialised
                and (
                    internal_to_mermaid[node_id],
                    internal_to_mermaid[child_id],
                )
                not in pairs
            ):
                problems.append(f"父子边丢失：{node_id} → {child_id}")

    for relationship in sheet.relationships:
        source = internal_to_mermaid.get(relationship.source_id)
        target = internal_to_mermaid.get(relationship.target_id)
        if source is None or target is None:
            continue
        if not any(
            edge.style == "dashed" and edge.source == source and edge.target == target
            for edge in graph.edges
        ):
            problems.append(f"关联关系丢失：{relationship.id}")

    endpoints = {edge.source for edge in graph.edges} | {edge.target for edge in graph.edges}
    dangling = endpoints - node_ids
    if dangling:
        problems.append("边指向不存在的节点：" + ", ".join(sorted(dangling)))

    return problems


def assert_valid_graph(sheet: Sheet, graph: Graph, *, mode: str = "tree") -> None:
    problems = validate_graph(sheet, graph, mode=mode)
    if problems:
        raise GraphValidationError(f"Sheet「{sheet.title}」结构校验失败：" + "；".join(problems))
