"""Mermaid escaping and rendering tests.

These guard the most fragile part of the pipeline: a label that Mermaid cannot
parse produces an empty diagram, which a naive test ("file exists") would miss.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from xmind2obsidian.core.errors import InvalidInputError
from xmind2obsidian.core.mermaid_escaper import MermaidEscaper
from xmind2obsidian.exporters.mermaid import SHAPE_WRAPPERS, MermaidRenderer
from xmind_fixtures import build_graphs, write_zen_xmind


def test_escape_label_handles_quotes_entities_and_newlines() -> None:
    escaped = MermaidEscaper.escape_label('A "B" <C> & D # E\nF')
    assert escaped == "A #quot;B#quot; #lt;C#gt; #amp; D #35; E<br/>F"


def test_escape_label_falls_back_for_empty_text() -> None:
    assert MermaidEscaper.escape_label(None) == "（无标题）"
    assert MermaidEscaper.escape_label("   ") == "（无标题）"


def test_node_ids_are_deterministic_and_safe() -> None:
    assert MermaidEscaper.generate_node_id(1) == "N0001"
    assert MermaidEscaper.generate_node_id(42) == "N0042"
    assert MermaidEscaper.generate_node_id(42).isascii()


def test_escape_edge_label_escapes_pipe() -> None:
    assert MermaidEscaper.escape_edge_label("A|B") == "A#124;B"
    assert MermaidEscaper.escape_edge_label("") is None


def test_render_tree_graph(legacy_file: Path) -> None:
    graph = build_graphs(legacy_file)[0]
    text = MermaidRenderer().render(graph)
    lines = text.splitlines()

    assert lines[0] == "flowchart TD"
    assert "%% sheet: 项目流程" in lines[1]
    assert 'N0001["项目规划"]' in text
    assert 'N0003{"是否通过审核？"}' in text
    assert "N0001 --> N0002" in text
    assert 'N0002 -.->|"前置"| N0003' in text


def test_render_flow_graph_labels_edges(legacy_file: Path) -> None:
    from xmind2obsidian.core.options import ConvertOptions

    graph = build_graphs(legacy_file, ConvertOptions(mode="flow"))[0]
    text = MermaidRenderer().render(graph)

    assert '|"是"|' in text
    assert '|"否"|' in text
    assert "是否通过审核？" in text


def test_special_characters_do_not_break_rendering(tmp_path: Path) -> None:
    title = '系统部署：Windows (11) 数据库 | Redis API "接口" 流程结束 end <配置文件>'
    file = write_zen_xmind(
        tmp_path / "special.xmind",
        [{"title": "S", "root": {"title": title, "children": [{"title": "结束"}]}}],
    )
    graph = build_graphs(file)[0]
    text = MermaidRenderer().render(graph)

    assert "#quot;" in text
    assert "#lt;配置文件#gt;" in text
    assert "Windows (11)" in text
    assert "<配置文件>" not in text
    assert 'N0001["' in text


def test_newlines_become_br_tags(tmp_path: Path) -> None:
    file = write_zen_xmind(
        tmp_path / "multiline.xmind",
        [{"title": "S", "root": {"title": "第一行\n第二行"}}],
    )
    graph = build_graphs(file)[0]
    text = MermaidRenderer().render(graph)
    assert "第一行<br/>第二行" in text


def test_every_shape_has_a_wrapper(legacy_file: Path) -> None:
    from xmind2obsidian.core.models import SHAPE_BY_NODE_TYPE

    assert set(SHAPE_WRAPPERS) >= set(SHAPE_BY_NODE_TYPE.values())


def test_invalid_direction_is_rejected(legacy_file: Path) -> None:
    graph = build_graphs(legacy_file)[0]
    graph.direction = "SIDEWAYS"
    with pytest.raises(InvalidInputError):
        MermaidRenderer().render(graph)
