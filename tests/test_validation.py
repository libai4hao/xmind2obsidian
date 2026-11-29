"""Graph validation tests: the check must catch silent data loss."""

from __future__ import annotations

from pathlib import Path

import pytest

from xmind2obsidian.core.errors import GraphValidationError
from xmind2obsidian.core.graph_builder import GraphEdge, build_sheet_graphs
from xmind2obsidian.core.options import ConvertOptions
from xmind2obsidian.core.validation import assert_valid_graph, validate_graph
from xmind_fixtures import build_graphs, load_document


def test_sound_graph_has_no_problems(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    assert validate_graph(sheet, graph, mode="tree") == []


def test_missing_node_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    graph.nodes.pop(0)

    problems = validate_graph(sheet, graph, mode="tree")
    assert any("节点丢失" in problem for problem in problems)
    with pytest.raises(GraphValidationError):
        assert_valid_graph(sheet, graph, mode="tree")


def test_missing_parent_edge_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    graph.edges = [edge for edge in graph.edges if edge.label is not None]

    problems = validate_graph(sheet, graph, mode="tree")
    assert any("父子边丢失" in problem for problem in problems)


def test_dangling_edge_target_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    graph.edges.append(GraphEdge(source="N0001", target="N9999"))

    problems = validate_graph(sheet, graph, mode="tree")
    assert any("不存在的节点" in problem for problem in problems)


def test_merged_condition_nodes_are_allowed_in_flow_mode(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions(mode="flow"))[0]
    assert validate_graph(sheet, graph, mode="flow") == []
    assert any("tree 模式" in problem for problem in validate_graph(sheet, graph, mode="tree"))


def test_rendered_graph_matches_ir_counts(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_graphs(legacy_file)[0]
    assert len(graph.nodes) == len(sheet.nodes)
    assert len(graph.scope_ids) == len(sheet.nodes)
