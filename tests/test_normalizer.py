"""IR tests: id generation, parent/child consistency, relationship resolution."""

from __future__ import annotations

import pytest

from xmind2obsidian.adapters.base import RawDocument, RawRelationship, RawSheet, RawTopic
from xmind2obsidian.core.errors import ParseError
from xmind2obsidian.core.models import NodeType, TopicNode
from xmind2obsidian.core.normalizer import Normalizer


def _topic(
    title: str, source_id: str | None = None, children: list | None = None, **kwargs
) -> RawTopic:
    return RawTopic(title=title, source_id=source_id, children=children or [], **kwargs)


def _document(sheets: list[RawSheet], source_format: str = "xmind8") -> RawDocument:
    return RawDocument(source_path="sample.xmind", source_format=source_format, sheets=sheets)


def test_ids_are_unique_across_sheets() -> None:
    document = Normalizer().normalize(
        _document(
            [
                RawSheet(title="一", root=_topic("根一", "a", [_topic("子一", "a1")])),
                RawSheet(title="二", root=_topic("根二", "b", [_topic("子二", "b1")])),
            ]
        )
    )

    ids = [node.id for sheet in document.sheets for node in sheet.iter_nodes()]
    assert len(ids) == len(set(ids)) == 4
    assert ids == ["n0001", "n0002", "n0003", "n0004"]


def test_normalizer_can_be_reused_without_id_growth() -> None:
    normalizer = Normalizer()
    first = normalizer.normalize(_document([RawSheet(title="S", root=_topic("根", "r"))]))
    second = normalizer.normalize(_document([RawSheet(title="S", root=_topic("根", "r"))]))

    assert first.sheets[0].root_id == "n0001"
    assert second.sheets[0].root_id == "n0001"


def test_parent_child_links_are_internally_consistent() -> None:
    document = Normalizer().normalize(
        _document(
            [RawSheet(title="S", root=_topic("根", "r", [_topic("甲", "a"), _topic("乙", "b")]))]
        )
    )
    sheet = document.sheets[0]
    root = sheet.nodes[sheet.root_id]

    assert root.parent_id is None
    assert [sheet.nodes[child].title for child in root.children] == ["甲", "乙"]
    for child in root.children:
        assert sheet.nodes[child].parent_id == root.id
        assert sheet.nodes[child].depth == 1


def test_duplicate_titles_get_distinct_ids() -> None:
    document = Normalizer().normalize(
        _document(
            [
                RawSheet(
                    title="S", root=_topic("根", "r", [_topic("同名", "a"), _topic("同名", "b")])
                )
            ]
        )
    )
    sheet = document.sheets[0]
    children = sheet.nodes[sheet.root_id].children
    assert len(set(children)) == 2
    assert [sheet.nodes[child].title for child in children] == ["同名", "同名"]


def test_empty_titles_fall_back_with_warning() -> None:
    document = Normalizer(empty_title_label="（空）").normalize(
        _document([RawSheet(title="", root=_topic("   ", "r", [_topic("子")]))])
    )
    sheet = document.sheets[0]
    assert sheet.title == "Sheet 1"
    assert sheet.nodes[sheet.root_id].title == "（空）"
    assert sheet.nodes["n0002"].title == "子"
    assert any("文本为空" in warning for warning in sheet.warnings)
    assert any("缺少标题" in warning for warning in sheet.warnings)


def test_duplicate_source_ids_are_reported() -> None:
    document = Normalizer().normalize(
        _document([RawSheet(title="S", root=_topic("根", "dup", [_topic("子", "dup")]))])
    )
    assert any("重复的 XMind 节点 ID" in warning for warning in document.sheets[0].warnings)


def test_relationships_resolve_to_internal_ids() -> None:
    document = Normalizer().normalize(
        _document(
            [
                RawSheet(
                    title="S",
                    root=_topic("根", "r", [_topic("甲", "a"), _topic("乙", "b")]),
                    relationships=[RawRelationship(source_id="a", target_id="b", title="依赖")],
                )
            ]
        )
    )
    sheet = document.sheets[0]
    relationship = sheet.relationships[0]
    assert sheet.nodes[relationship.source_id].title == "甲"
    assert sheet.nodes[relationship.target_id].title == "乙"
    assert relationship.source_xmind_id == "a"
    assert relationship.title == "依赖"


def test_dangling_relationship_is_dropped_with_warning() -> None:
    document = Normalizer().normalize(
        _document(
            [
                RawSheet(
                    title="S",
                    root=_topic("根", "r", [_topic("甲", "a")]),
                    relationships=[RawRelationship(source_id="a", target_id="missing")],
                )
            ]
        )
    )
    assert document.sheets[0].relationships == []
    assert any("端点不存在" in warning for warning in document.sheets[0].warnings)


def test_notes_are_trimmed() -> None:
    document = Normalizer().normalize(
        _document([RawSheet(title="S", root=_topic("根", "r", notes="  两行\n备注  \n"))])
    )
    sheet = document.sheets[0]
    assert sheet.nodes[sheet.root_id].notes == "两行\n备注"


def test_node_types_and_root_marker() -> None:
    document = Normalizer().normalize(
        _document(
            [
                RawSheet(
                    title="S",
                    root=_topic(
                        "流程",
                        "r",
                        [_topic("是否通过？", "d"), _topic("普通步骤", "s")],
                    ),
                )
            ]
        )
    )
    sheet = document.sheets[0]
    assert sheet.nodes[sheet.root_id].node_type is NodeType.TOPIC
    assert sheet.nodes["n0002"].node_type is NodeType.DECISION
    assert sheet.nodes["n0003"].node_type is NodeType.STEP


def test_invisible_only_titles_use_the_empty_placeholder() -> None:
    document = Normalizer(empty_title_label="（空）").normalize(
        _document([RawSheet(title="S", root=_topic("\u200b\ufeff\u202e", "r"))])
    )

    sheet = document.sheets[0]
    assert sheet.nodes[sheet.root_id].title == "（空）"
    assert any("文本为空" in warning for warning in sheet.warnings)


def test_empty_raw_document_is_a_parse_error() -> None:
    with pytest.raises(ParseError, match="没有任何 Sheet"):
        Normalizer().normalize(
            RawDocument(source_path="empty.xmind", source_format="xmind8", sheets=[])
        )


def test_topic_node_accepts_a_string_type() -> None:
    node = TopicNode(id="n1", title="判断？", node_type="decision")

    assert node.node_type is NodeType.DECISION


def test_duplicate_labels_inside_one_node_are_collapsed() -> None:
    root = RawTopic(title="根", labels=["重复", "重复", " 其它 "], markers=["m1", "m1"])
    sheet = (
        Normalizer()
        .normalize(
            RawDocument(
                source_path="labels.xmind",
                source_format="xmind8",
                sheets=[RawSheet(title="S", root=root)],
            )
        )
        .sheets[0]
    )

    node = sheet.nodes[sheet.root_id]
    assert node.labels == ["重复", "其它"]
    assert node.markers == ["m1"]
