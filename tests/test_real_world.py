"""End-to-end tests on files shaped exactly like real XMind app exports.

The minimal fixtures in ``conftest`` describe *structures*; these tests add the
noise a real export carries — theme/style blocks, a compatibility ``content.xml``
stub next to the real ``content.json``, rich-text notes, markers, summaries and
boundaries, an unbalanced map, six nesting levels. Everything here is generated
on the fly, so the repository still ships no binary samples.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from xmind2obsidian import ConvertOptions, convert_directory, convert_file
from xmind2obsidian.adapters import detect_format, parse_xmind
from xmind2obsidian.core.graph_builder import build_sheet_graphs
from xmind2obsidian.core.validation import validate_graph
from xmind_fixtures import (
    count_raw_topics,
    load_document,
    mermaid_blocks,
    mermaid_map_rows,
    mermaid_node_ids,
    write_realistic_zen_xmind,
    write_zen_xmind,
)


def test_real_shaped_export_keeps_every_topic(realistic_zen_file: Path) -> None:
    document = parse_xmind(realistic_zen_file)
    ir = load_document(realistic_zen_file)

    assert document.source_format == "xmind_zen"
    assert len(document.sheets) == 1
    assert document.sheets[0].title == "导图 1"
    assert count_raw_topics(document) == 42
    assert ir.sheets[0].node_count == 42


def test_compatibility_stub_xml_never_shortens_the_map(tmp_path: Path) -> None:
    """The stub XML holds 15 topics; losing it must not change the result."""
    with_stub = write_realistic_zen_xmind(tmp_path / "with.xmind", include_stub_xml=True)
    without_stub = write_realistic_zen_xmind(tmp_path / "without.xmind", include_stub_xml=False)

    assert count_raw_topics(parse_xmind(with_stub)) == 42
    assert count_raw_topics(parse_xmind(without_stub)) == 42

    first = convert_file(with_stub, tmp_path / "a", ConvertOptions())
    second = convert_file(without_stub, tmp_path / "b", ConvertOptions())
    assert first.status == "success" and second.status == "success"
    assert first.nodes == second.nodes == 42


def test_topic_level_summaries_and_boundaries_are_reported(realistic_zen_file: Path) -> None:
    """XMind 2020+ stores summaries next to the children, not inside them."""
    warnings = parse_xmind(realistic_zen_file).warnings

    assert "已忽略 1 个 boundary 项（不参与流程图）" in warnings
    assert "已忽略 1 个 summary 项（不参与流程图）" in warnings


def test_summary_range_and_summary_topic_are_counted_once(tmp_path: Path) -> None:
    """Both containers present must stay one summary, not two."""
    content = json.dumps(
        [
            {
                "id": "s",
                "title": "导图 1",
                "rootTopic": {
                    "id": "r",
                    "title": "根",
                    "summaries": [{"id": "sm1", "range": "(0,1)", "topicId": "sm-topic"}],
                    "children": {
                        "attached": [{"id": "c1", "title": "子"}],
                        "summary": [{"id": "sm-topic", "title": "小结"}],
                    },
                },
            }
        ],
        ensure_ascii=False,
    )
    path = tmp_path / "summary.xmind"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", content)

    warnings = parse_xmind(path).warnings

    assert [warning for warning in warnings if "summary" in warning] == [
        "已忽略 1 个 summary 项（不参与流程图）"
    ]


def test_markers_labels_and_links_reach_the_note(realistic_zen_file: Path, tmp_path: Path) -> None:
    result = convert_file(realistic_zen_file, tmp_path / "out", ConvertOptions())
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")

    assert "标记：symbol-attention" in text
    assert "标记：star-red" in text
    assert "标记：c_symbol_heart" in text
    assert "标签：样式、重点" in text
    assert "链接：<https://cn.vuejs.org/guide/>" in text


def test_rich_text_notes_become_plain_text(realistic_zen_file: Path, tmp_path: Path) -> None:
    result = convert_file(realistic_zen_file, tmp_path / "out", ConvertOptions())
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")

    assert "渲染列表时使用 v-for，记得加 :key。" in text
    assert "<b>" not in text
    assert "在某一时刻会自动执行的函数（也叫钩子函数）" in text


def test_mermaid_hostile_text_is_escaped_but_kept_readable(
    realistic_zen_file: Path, tmp_path: Path
) -> None:
    result = convert_file(realistic_zen_file, tmp_path / "out", ConvertOptions())
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")

    # Interpolation braces are legal inside a quoted label and stay as written.
    assert '["插值表达式{{xxx}}"]' in text
    # Angle brackets and quotes must not reach the Mermaid parser raw.
    assert "示例：#lt;span v-html=#quot;rawHtml#quot;#gt;#lt;/span#gt;" in text
    assert '<span v-html="rawHtml">' not in text


def test_deepest_topic_keeps_its_depth_and_id(realistic_zen_file: Path, tmp_path: Path) -> None:
    sheet = load_document(realistic_zen_file).sheets[0]
    deepest = max(sheet.nodes.values(), key=lambda node: node.depth)
    assert deepest.depth == 5
    assert deepest.title == '示例：<span v-html="rawHtml"></span>'

    result = convert_file(realistic_zen_file, tmp_path / "out", ConvertOptions())
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")
    assert f"| {deepest.source_id} |" in text


def test_every_rendered_graph_passes_the_structure_check(realistic_zen_file: Path) -> None:
    for mode in ("tree", "flow"):
        options = ConvertOptions(mode=mode)
        sheet = load_document(realistic_zen_file, options).sheets[0]
        graphs = build_sheet_graphs(sheet, options)
        assert graphs
        for graph in graphs:
            assert validate_graph(sheet, graph, mode=mode) == []


def test_split_covers_every_node_exactly_once(realistic_zen_file: Path, tmp_path: Path) -> None:
    options = ConvertOptions(max_nodes_per_graph=10)
    result = convert_file(realistic_zen_file, tmp_path / "out", options)
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")

    blocks = mermaid_blocks(text)
    assert len(blocks) > 1
    ids = [node_id for block in blocks for node_id in mermaid_node_ids(block)]
    # Every block gets its own id range, so nothing is numbered twice.
    assert len(ids) == len(set(ids))

    sheet = load_document(realistic_zen_file, options).sheets[0]
    graphs = build_sheet_graphs(sheet, options)
    # Blocks repeat the path from the central topic down to their own branch, so
    # a topic may appear in several blocks — but no topic may be missing.
    covered = set().union(*(graph.scope_ids for graph in graphs))
    assert covered == set(sheet.nodes)
    for graph in graphs:
        assert validate_graph(sheet, graph) == []


def test_second_run_is_byte_identical_and_adds_no_copies(
    realistic_zen_file: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    convert_file(realistic_zen_file, out, ConvertOptions())
    first = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in out.glob("*.md")}

    convert_file(realistic_zen_file, out, ConvertOptions())
    second = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in out.glob("*.md")}

    assert first == second
    assert len(second) == 1


def test_batch_with_same_sheet_titles_keeps_both_notes(
    realistic_zen_dir: Path, tmp_path: Path
) -> None:
    batch = convert_directory(realistic_zen_dir, tmp_path / "out", ConvertOptions(recursive=True))

    assert batch.total_files == 2
    assert batch.success_count == 2
    written = sorted(path.name for path in (tmp_path / "out").rglob("*.md"))
    assert written == ["02_基础语法.md", "03_组件相关语法.md"]


def test_mmd_output_holds_one_diagram_per_file(realistic_zen_file: Path, tmp_path: Path) -> None:
    result = convert_file(
        realistic_zen_file, tmp_path / "out", ConvertOptions(output_format="both")
    )
    assert len(result.outputs) == 2

    mmd = next(path for path in (tmp_path / "out").glob("*.mmd"))
    text = mmd.read_text(encoding="utf-8")
    assert text.count("flowchart ") == 1
    assert text.startswith("flowchart TD")


def test_plain_metadata_object_is_not_read_as_2026(realistic_zen_file: Path) -> None:
    assert detect_format(realistic_zen_file).value == "xmind_zen"


def test_diamond_topic_is_counted_when_the_sheet_is_split(tmp_path: Path) -> None:
    """A real 2021 export pairs one "……？" topic with dozens of plain siblings.

    A node id is followed by ``[`` for a rectangle and ``{`` for a diamond, so a
    reader that only matches ``[`` silently drops every decision node — which is
    how the first version of the sample test counted 32 ids on a 33-topic map.
    Splitting adds the repeated ancestor chain on top of that.
    """
    root = {
        "id": "root",
        "title": "总览",
        "children": [
            {
                "id": f"b{branch}",
                "title": f"分支 {branch}",
                "children": [
                    {"id": f"b{branch}-{leaf}", "title": f"条目 {branch}.{leaf}"}
                    for leaf in range(1, 6)
                ],
            }
            for branch in range(1, 6)
        ]
        + [
            {
                "id": "ask",
                "title": "是否读完？",
                "children": [
                    {"id": "yes", "title": "是", "children": [{"id": "next", "title": "下一章"}]},
                    {"id": "no", "title": "否", "children": [{"id": "again", "title": "再读一遍"}]},
                ],
            }
        ],
    }
    file = write_zen_xmind(tmp_path / "diamond.xmind", [{"title": "导图 1", "root": root}])
    options = ConvertOptions(max_nodes_per_graph=10)
    result = convert_file(file, tmp_path / "out", options)
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")

    assert '{"是否读完？"}' in text, "夹具应渲染出菱形节点"
    blocks = mermaid_blocks(text)
    assert len(blocks) > 1, "36 个节点的图在 10 个/块的限制下应被拆开"

    declared = [node_id for block in blocks for node_id in mermaid_node_ids(block)]
    rows = mermaid_map_rows(text)
    assert len(declared) == len(rows)
    assert len(declared) == len(set(declared))

    sheet = load_document(file, options).sheets[0]
    expected = {node.source_id or node.id for node in sheet.nodes.values()}
    assert len(expected) == 36
    assert {xmind_id for _, xmind_id in rows} == expected


def test_optional_backend_agrees_on_a_real_shaped_file(realistic_zen_file: Path) -> None:
    pytest.importorskip("xmindparser", reason="需要安装可选后端 xmindparser")

    builtin = count_raw_topics(parse_xmind(realistic_zen_file))
    library = count_raw_topics(parse_xmind(realistic_zen_file, backend="xmindparser"))

    assert builtin == library == 42
