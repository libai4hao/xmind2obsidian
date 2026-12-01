"""Graph building tests: structure preservation, shapes, flow rewiring."""

from __future__ import annotations

from pathlib import Path

import pytest

from xmind2obsidian.adapters.base import RawDocument, RawSheet, RawTopic
from xmind2obsidian.core.graph_builder import GraphBuilder, build_sheet_graphs
from xmind2obsidian.core.models import NodeType
from xmind2obsidian.core.normalizer import Normalizer
from xmind2obsidian.core.options import ConvertOptions
from xmind2obsidian.core.rule_engine import RuleEngine, RuleSet
from xmind_fixtures import build_graphs, load_document


def test_tree_mode_preserves_every_node_and_parent_edge(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]

    assert graph.node_count == sheet.node_count == 7
    parents = {(node.id, child_id) for node in sheet.iter_nodes() for child_id in node.children}
    id_map = {node.internal_id: node.id for node in graph.nodes}
    for parent_id, child_id in parents:
        assert (id_map[parent_id], id_map[child_id]) in {
            (edge.source, edge.target) for edge in graph.edges
        }


def test_root_and_decision_shapes(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]

    by_title = {node.label: node for node in graph.nodes}
    assert by_title["项目规划"].shape == "rect"
    assert by_title["是否通过审核？"].shape == "diamond"


def test_relationships_render_as_dashed_edges(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions())[0]

    dashed = [edge for edge in graph.edges if edge.style == "dashed"]
    assert len(dashed) == 1
    assert dashed[0].label == "前置"


def test_flow_mode_merges_condition_labels(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions(mode="flow"))[0]

    merged_titles = {sheet.nodes[internal_id].title for internal_id in graph.merged_ids}
    assert merged_titles == {"是", "否"}
    assert graph.node_count == 5

    labelled = [(edge.label, edge.target) for edge in graph.edges if edge.label in {"是", "否"}]
    assert len(labelled) == 2

    id_map = {node.id: node.label for node in graph.nodes}
    targets = {id_map[target] for _, target in labelled}
    assert targets == {"进入下一阶段", "返回修改"}


def test_flow_mode_keeps_leaf_condition_nodes_visible() -> None:
    root = RawTopic(
        title="审核",
        children=[
            RawTopic(
                title="是否通过？",
                children=[RawTopic(title="是"), RawTopic(title="否")],
            )
        ],
    )
    options = ConvertOptions(mode="flow")
    document = Normalizer().normalize(
        RawDocument(
            source_path="x.xmind",
            source_format="xmind8",
            sheets=[RawSheet(title="S", root=root)],
        )
    )
    sheet = document.sheets[0]
    graph = build_sheet_graphs(sheet, options)[0]

    labels = {node.label for node in graph.nodes}
    assert {"是", "否"} <= labels
    assert not graph.merged_ids


def test_start_and_end_rules_use_stadium_shape() -> None:
    root = RawTopic(
        title="流程",
        children=[RawTopic(title="开始"), RawTopic(title="处理"), RawTopic(title="完成")],
    )
    rules = RuleSet(start_keywords=("开始",), end_keywords=("完成",))
    document = Normalizer(rules=RuleEngine(rules)).normalize(
        RawDocument(
            source_path="x.xmind",
            source_format="xmind8",
            sheets=[RawSheet(title="S", root=root)],
        )
    )
    sheet = document.sheets[0]
    graph = build_sheet_graphs(sheet, ConvertOptions(rules=rules))[0]

    shapes = {node.label: node.shape for node in graph.nodes}
    assert shapes["开始"] == "stadium"
    assert shapes["完成"] == "stadium"
    assert shapes["处理"] == "rect"
    assert {node.node_type for node in graph.nodes} >= {NodeType.START, NodeType.END}


def test_branch_graph_is_limited_to_root_plus_branch(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]
    branch_id = sheet.nodes[sheet.root_id].children[1]
    builder = GraphBuilder(direction="TD", mode="tree")
    graph = builder.build(sheet, branch_root=branch_id)

    titles = {node.label for node in graph.nodes}
    assert titles == {"项目规划", "是否通过审核？", "是", "进入下一阶段", "否", "返回修改"}
    assert "需求分析" not in titles


def test_split_large_sheet_produces_multiple_graphs() -> None:
    root = RawTopic(
        title="大图",
        children=[
            RawTopic(
                title=f"分支{i}",
                children=[RawTopic(title=f"节点{i}-{j}") for j in range(6)],
            )
            for i in range(3)
        ],
    )
    options = ConvertOptions(split_large_sheets=True, max_nodes_per_graph=8)
    document = Normalizer().normalize(
        RawDocument(
            source_path="x.xmind",
            source_format="xmind8",
            sheets=[RawSheet(title="S", root=root)],
        )
    )
    sheet = document.sheets[0]
    graphs = build_sheet_graphs(sheet, options)

    assert len(graphs) == 3
    assert all(graph.block_title.startswith("分支") for graph in graphs)
    ids = [node.id for graph in graphs for node in graph.nodes]
    assert len(ids) == len(set(ids))


def test_sheet_root_type_is_topic(zen_file: Path) -> None:
    sheet = load_document(zen_file).sheets[0]
    graph = build_graphs(zen_file)[0]
    root_node = next(node for node in graph.nodes if node.internal_id == sheet.root_id)
    assert root_node.node_type is NodeType.TOPIC


def test_flow_mode_preserves_relationships_incident_to_conditions() -> None:
    from xmind2obsidian.adapters.base import RawRelationship

    root = RawTopic(
        title="流程",
        children=[
            RawTopic(
                title="是否通过？",
                children=[
                    RawTopic(
                        title="是",
                        source_id="yes",
                        children=[RawTopic(title="继续")],
                    ),
                    RawTopic(title="否", children=[RawTopic(title="返回")]),
                ],
            ),
            RawTopic(title="结束", source_id="end"),
        ],
    )
    document = Normalizer().normalize(
        RawDocument(
            source_path="flow.xmind",
            source_format="xmind8",
            sheets=[
                RawSheet(
                    title="S",
                    root=root,
                    relationships=[RawRelationship(source_id="yes", target_id="end", title="跳转")],
                )
            ],
        )
    )

    graph = build_sheet_graphs(document.sheets[0], ConvertOptions(mode="flow"))[0]

    condition = next(node for node in graph.nodes if node.label == "是")
    assert condition.internal_id not in graph.merged_ids
    assert any(
        edge.style == "dashed" and edge.source == condition.id and edge.label == "跳转"
        for edge in graph.edges
    )


# ---------------------------------------------------------------------------
# Edge branches: broken references, nested conditions, per-branch limits
# ---------------------------------------------------------------------------
def _document_from(root: RawTopic, relationships=None):
    return Normalizer().normalize(
        RawDocument(
            source_path="edge.xmind",
            source_format="xmind8",
            sheets=[RawSheet(title="S", root=root, relationships=relationships or [])],
        )
    )


def test_unknown_branch_root_is_rejected(legacy_file: Path) -> None:
    sheet = load_document(legacy_file).sheets[0]

    with pytest.raises(KeyError, match="分支根节点不存在"):
        GraphBuilder().build(sheet, branch_root="does-not-exist")


def test_flow_mode_keeps_a_non_condition_child_visible() -> None:
    root = RawTopic(
        title="流程",
        children=[
            RawTopic(
                title="是否通过？",
                children=[
                    RawTopic(title="是", children=[RawTopic(title="继续")]),
                    RawTopic(title="补充材料"),
                ],
            )
        ],
    )
    sheet = _document_from(root).sheets[0]

    graph = build_sheet_graphs(sheet, ConvertOptions(mode="flow"))[0]

    titles = {node.label for node in graph.nodes}
    assert "补充材料" in titles
    assert {sheet.nodes[internal_id].title for internal_id in graph.merged_ids} == {"是"}


def test_nested_condition_labels_expand_to_the_real_target() -> None:
    root = RawTopic(
        title="流程",
        children=[
            RawTopic(
                title="是否通过？",
                children=[
                    RawTopic(
                        title="是",
                        children=[
                            RawTopic(
                                title="需要复核？",
                                children=[
                                    RawTopic(title="是", children=[RawTopic(title="进入发布")]),
                                ],
                            )
                        ],
                    ),
                    RawTopic(title="否", children=[RawTopic(title="返回修改")]),
                ],
            )
        ],
    )
    sheet = _document_from(root).sheets[0]

    graph = build_sheet_graphs(sheet, ConvertOptions(mode="flow"))[0]

    labels = {node.label for node in graph.nodes}
    assert {"需要复核？", "进入发布", "返回修改"} <= labels
    merged_titles = {sheet.nodes[internal_id].title for internal_id in graph.merged_ids}
    assert merged_titles == {"是", "否"}
    # Both branches of the outer decision collapse into edge labels, including
    # the chain that runs through a nested decision.
    assert [edge.label for edge in graph.edges].count("是") == 2


def test_duplicate_child_reference_does_not_loop_or_duplicate_nodes() -> None:
    decision = RawTopic(
        title="是否通过？", children=[RawTopic(title="是", children=[RawTopic(title="进入")])]
    )
    sheet = _document_from(RawTopic(title="流程", children=[decision])).sheets[0]
    decision_id = sheet.nodes[sheet.root_id].children[0]
    condition_id = sheet.nodes[decision_id].children[0]
    sheet.nodes[decision_id].children.append(condition_id)

    graph = GraphBuilder(mode="flow").build(sheet)

    assert graph.node_count == 3
    assert len(graph.nodes) == len({node.internal_id for node in graph.nodes})
    assert {sheet.nodes[internal_id].title for internal_id in graph.merged_ids} == {"是"}


def test_cycles_and_dangling_references_terminate_without_extra_nodes() -> None:
    """A malformed IR must not spin forever inside the traversal."""
    root = RawTopic(title="根", children=[RawTopic(title="甲"), RawTopic(title="乙")])
    sheet = _document_from(root).sheets[0]
    branch_id = sheet.nodes[sheet.root_id].children[0]
    sheet.nodes[branch_id].children.append(sheet.root_id)  # cycle back to the root
    sheet.nodes[branch_id].children.append("ghost")  # dangling id

    scope = set(sheet.nodes)
    bucket: set[str] = set()
    GraphBuilder._collect_subtree(sheet, branch_id, bucket)
    # The dangling id is skipped without being walked, and it never enters the
    # scope either: a phantom id in scope would be reported as a lost node by
    # the structural check.
    assert bucket == set(sheet.nodes)
    assert "ghost" not in bucket

    graph = GraphBuilder().build(sheet)

    assert {node.internal_id for node in graph.nodes} == scope


def test_branch_over_the_limit_is_split_one_level_deeper() -> None:
    root = RawTopic(
        title="大图",
        children=[
            RawTopic(title=f"小分支{i}", children=[RawTopic(title=f"叶{i}")]) for i in range(2)
        ]
        + [
            RawTopic(
                title="超大分支",
                children=[RawTopic(title=f"节点{i}") for i in range(10)],
            )
        ],
    )
    options = ConvertOptions(max_nodes_per_graph=8)
    sheet = _document_from(root).sheets[0]

    graphs = build_sheet_graphs(sheet, options)

    # 超大分支 on its own is still too big, so it is split by *its* children
    # instead of being emitted as one oversized diagram.
    big = [graph for graph in graphs if graph.block_title.startswith("节点")]
    assert len(big) == 10
    for graph in big:
        assert graph.node_count <= options.max_nodes_per_graph
        assert not graph.fallback
    # every topic still lands in exactly one block, plus the repeated path
    covered = set().union(*(graph.scope_ids for graph in graphs))
    assert covered == set(sheet.nodes)


def test_relationship_inside_one_branch_is_still_drawn() -> None:
    from xmind2obsidian.core.models import Relationship

    root = RawTopic(
        title="大图",
        children=[
            RawTopic(
                title="分支甲",
                children=[
                    RawTopic(title=f"甲-{i}", children=[RawTopic(title=f"甲-{i}-叶")])
                    for i in range(4)
                ],
            ),
            RawTopic(title="分支乙", children=[RawTopic(title="乙-叶")]),
        ],
    )
    sheet = _document_from(root).sheets[0]
    # A relationship between two nodes of the same branch survives the split.
    branch_children = sheet.nodes[sheet.nodes[sheet.root_id].children[0]].children
    sheet.relationships = [
        Relationship(
            id="rel-0001",
            source_id=branch_children[0],
            target_id=branch_children[1],
            title="同分支",
            source_xmind_id="a",
            target_xmind_id="b",
        )
    ]

    graphs = build_sheet_graphs(sheet, ConvertOptions(max_nodes_per_graph=10))

    dashed = [edge for graph in graphs for edge in graph.edges if edge.style == "dashed"]
    assert len(dashed) == 1
    assert not any("跨图表分块" in warning for graph in graphs for warning in graph.warnings)
