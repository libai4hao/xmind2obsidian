"""Graph validation tests: the check must catch silent data loss."""

from __future__ import annotations

from dataclasses import replace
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


def test_parent_edge_style_confusion_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    parent_edge = next(edge for edge in graph.edges if edge.style == "solid" and edge.label is None)
    parent_edge.style = "dashed"

    problems = validate_graph(sheet, graph, mode="tree")

    assert any("父子边丢失" in problem for problem in problems)


def test_relationship_label_change_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    relationship_edge = next(edge for edge in graph.edges if edge.style == "dashed")
    relationship_edge.label = "被改写"

    problems = validate_graph(sheet, graph, mode="tree")

    assert any("关联关系" in problem and "标签" in problem for problem in problems)


def test_duplicate_relationship_loss_is_detected() -> None:
    from xmind2obsidian.adapters.base import RawDocument, RawRelationship, RawSheet, RawTopic
    from xmind2obsidian.core.normalizer import Normalizer

    root = RawTopic(
        title="根",
        children=[RawTopic(title="甲", source_id="a"), RawTopic(title="乙", source_id="b")],
    )
    sheet = (
        Normalizer()
        .normalize(
            RawDocument(
                source_path="dup.xmind",
                source_format="xmind8",
                sheets=[
                    RawSheet(
                        title="S",
                        root=root,
                        relationships=[
                            RawRelationship(source_id="a", target_id="b", title="依赖"),
                            RawRelationship(source_id="a", target_id="b", title="依赖"),
                        ],
                    )
                ],
            )
        )
        .sheets[0]
    )
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    dashed = [edge for edge in graph.edges if edge.style == "dashed"]
    assert len(dashed) == 2
    graph.edges.remove(dashed[0])

    problems = validate_graph(sheet, graph, mode="tree")

    assert any("关联关系" in problem and "丢失" in problem for problem in problems)


def test_condition_target_multiplicity_loss_is_detected() -> None:
    from xmind2obsidian.adapters.base import RawDocument, RawSheet, RawTopic
    from xmind2obsidian.core.normalizer import Normalizer

    root = RawTopic(
        title="根",
        children=[
            RawTopic(
                title="判断？",
                children=[
                    RawTopic(title="是", children=[RawTopic(title="甲")]),
                    RawTopic(title="是", children=[RawTopic(title="乙")]),
                ],
            )
        ],
    )
    sheet = (
        Normalizer()
        .normalize(
            RawDocument(
                source_path="branches.xmind",
                source_format="xmind8",
                sheets=[RawSheet(title="S", root=root)],
            )
        )
        .sheets[0]
    )
    graph = build_sheet_graphs(sheet, ConvertOptions(mode="flow"))[0]
    condition_edges = [edge for edge in graph.edges if edge.label == "是"]
    assert len(condition_edges) == 2
    graph.edges.remove(condition_edges[0])

    problems = validate_graph(sheet, graph, mode="flow")

    assert any("条件" in problem and "丢失" in problem for problem in problems)


# ---------------------------------------------------------------------------
# Negative cases for the self-check itself
# ---------------------------------------------------------------------------
def test_duplicate_mermaid_id_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    graph.nodes.append(replace(graph.nodes[0], internal_id="shadow"))

    problems = validate_graph(sheet, graph, mode="tree")

    assert any("节点 ID 重复" in problem for problem in problems)


def test_node_outside_the_branch_scope_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    outsider = replace(graph.nodes[-1], id="N9999", internal_id="ghost")
    graph.nodes.append(outsider)

    problems = validate_graph(sheet, graph, mode="tree")

    assert any("作用域外节点" in problem for problem in problems)


def test_graph_pointing_at_a_missing_ir_node_is_detected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]
    del sheet.nodes[graph.nodes[-1].internal_id]

    problems = validate_graph(sheet, graph, mode="tree")

    assert any("IR 中不存在节点" in problem for problem in problems)


def test_relationship_landing_on_a_merged_condition_is_detected() -> None:
    from xmind2obsidian.adapters.base import RawDocument, RawSheet, RawTopic
    from xmind2obsidian.core.models import Relationship
    from xmind2obsidian.core.normalizer import Normalizer

    root = RawTopic(
        title="流程",
        children=[
            RawTopic(
                title="是否通过？",
                children=[RawTopic(title="是", children=[RawTopic(title="进入")])],
            ),
            RawTopic(title="结束"),
        ],
    )
    sheet = (
        Normalizer()
        .normalize(
            RawDocument(
                source_path="merged.xmind",
                source_format="xmind8",
                sheets=[RawSheet(title="S", root=root)],
            )
        )
        .sheets[0]
    )
    graph = build_sheet_graphs(sheet, ConvertOptions(mode="flow"))[0]
    merged_id = next(iter(graph.merged_ids))
    # A relationship is normally dropped from merging, so inject it afterwards.
    sheet.relationships = [
        Relationship(
            id="rel-0001",
            source_id=merged_id,
            target_id=sheet.root_id,
            title="越界",
            source_xmind_id="x",
            target_xmind_id="y",
        )
    ]

    problems = validate_graph(sheet, graph, mode="flow")

    assert any("关联关系端点被合并" in problem for problem in problems)
