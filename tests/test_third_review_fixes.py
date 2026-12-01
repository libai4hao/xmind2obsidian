"""Regression tests for the 2026-12-02 code review (third pass).

Every test here reproduces one finding from that report: the XMind 8 hyperlink
form, the encryption fallback, the Mermaid budget, the file-name rules, the
reservation window, the discovery filter, the version heuristic and the
"silent numbered copy" behaviour.
"""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest

from xmind2obsidian import ConvertOptions, convert_file
from xmind2obsidian.adapters import parse_xmind
from xmind2obsidian.adapters.archive import (
    _VERSION_TOKEN,
    _manifest_declares_encryption,
)
from xmind2obsidian.cli import main
from xmind2obsidian.core.errors import OutputWriteError
from xmind2obsidian.core.graph_builder import build_sheet_graphs
from xmind2obsidian.core.validation import validate_graph
from xmind2obsidian.exporters.mermaid import MermaidRenderer
from xmind2obsidian.infrastructure import file_writer
from xmind2obsidian.infrastructure.discovery import discover_xmind_files
from xmind2obsidian.infrastructure.file_writer import fit_filename, sanitize_filename
from xmind_fixtures import load_document, write_legacy_xmind, write_zen_xmind


def _topic(source_id: str, title: str, children: list | None = None) -> dict:
    node: dict = {"id": source_id, "title": title}
    if children:
        node["children"] = children
    return node


# 1. XMind 8 hyperlinks live in xlink:href --------------------------------------
def test_xmind8_xlink_hyperlink_is_read(tmp_path: Path) -> None:
    source = write_legacy_xmind(
        tmp_path / "xlink.xmind",
        [
            {
                "title": "链接",
                "root": {
                    "id": "root",
                    "title": "根",
                    "children": [
                        {
                            "id": "c1",
                            "title": "子主题",
                            "xlink_hyperlinks": ["https://example.com/xlink-target"],
                        },
                        {
                            "id": "c2",
                            "title": "旧写法",
                            "hyperlinks": ["https://example.com/plain-href"],
                        },
                    ],
                },
            }
        ],
    )

    raw = parse_xmind(source, backend="builtin")
    links = {child.title: child.hyperlinks for child in raw.sheets[0].root.children}
    assert links["子主题"] == ["https://example.com/xlink-target"]
    assert links["旧写法"] == ["https://example.com/plain-href"]


def test_xlink_hyperlink_reaches_the_note(tmp_path: Path) -> None:
    source = write_legacy_xmind(
        tmp_path / "xlink.xmind",
        [
            {
                "title": "链接",
                "root": {
                    "id": "root",
                    "title": "根",
                    "children": [
                        {
                            "id": "c1",
                            "title": "文档",
                            "xlink_hyperlinks": ["https://example.com/docs"],
                        }
                    ],
                },
            }
        ],
    )

    result = convert_file(source, tmp_path / "out")
    assert result.status == "success"
    text = (tmp_path / "out" / "xlink.md").read_text(encoding="utf-8")
    assert "https://example.com/docs" in text


def test_xlink_and_plain_href_are_both_kept(tmp_path: Path) -> None:
    """A topic carrying both attributes must not lose either link."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" '
        'xmlns:any="http://www.w3.org/1999/xlink" version="2.0">'
        '<sheet id="s"><title>S</title>'
        '<topic id="r" href="https://example.com/plain" any:href="https://example.com/xlink">'
        "<title>根</title></topic></sheet></xmap-content>"
    )
    path = tmp_path / "both.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("content.xml", xml.encode("utf-8"))

    raw = parse_xmind(path, backend="builtin")
    assert raw.sheets[0].root.hyperlinks == [
        "https://example.com/plain",
        "https://example.com/xlink",
    ]


# 2. The encryption fallback must not flag attachment paths ---------------------
def test_truncated_manifest_with_attachment_name_is_not_encrypted() -> None:
    payload = (
        b'<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">'
        b'<file-entry full-path="attachments/encryption-diagram.png" media-type="image/png">'
    )
    assert not _manifest_declares_encryption(payload)


def test_truncated_manifest_with_encryption_element_is_still_encrypted() -> None:
    payload = b'<manifest><encryption-data algorithm-name="AES"'
    assert _manifest_declares_encryption(payload)


def test_doctype_with_attachment_name_converts(tmp_path: Path) -> None:
    content = [{"id": "s", "title": "S", "rootTopic": {"id": "r", "title": "根"}}]
    manifest = (
        '<?xml version="1.0"?><!DOCTYPE manifest [<!ENTITY x "y">]>'
        '<manifest><file-entry full-path="attachments/encryption-diagram.png"/></manifest>'
    )
    path = tmp_path / "doctype.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("content.json", json.dumps(content, ensure_ascii=False))
        archive.writestr("META-INF/manifest.xml", manifest)

    assert convert_file(path, tmp_path / "out").success


# 3. Mermaid budget: split deeper, degrade when that is impossible --------------
def test_wide_branch_is_split_until_every_block_fits(tmp_path: Path) -> None:
    branches = [
        _topic(
            f"b{index}",
            f"子分支{index}",
            [_topic(f"b{index}-{leaf}", f"节点{index}-{leaf}") for leaf in range(9)],
        )
        for index in range(40)
    ]
    root = _topic("r", "根", [_topic("big", "唯一大分支", branches)])
    source = write_zen_xmind(tmp_path / "big.xmind", [{"title": "S", "root": root}])

    result = convert_file(source, tmp_path / "out")
    assert result.status == "success"

    sheet = load_document(source).sheets[0]
    graphs = build_sheet_graphs(
        sheet, ConvertOptions(), measure_chars=lambda graph: len(MermaidRenderer().render(graph))
    )
    assert len(graphs) > 1
    for graph in graphs:
        assert not graph.fallback
        assert graph.edge_count <= 500
        assert len(MermaidRenderer().render(graph)) <= 50000
        assert validate_graph(sheet, graph) == []


def test_unsplittable_chain_degrades_to_nested_list(tmp_path: Path) -> None:
    node = _topic("n119", "n119")
    for index in range(118, -1, -1):
        node = _topic(f"n{index}", f"n{index}", [node])
    source = write_zen_xmind(
        tmp_path / "chain.xmind",
        [{"title": "S", "root": _topic("r", "根", [node])}],
    )

    result = convert_file(
        source, tmp_path / "out", ConvertOptions(max_nodes_per_graph=20, output_format="both")
    )

    assert result.status == "success"
    assert any("降级为嵌套列表" in warning for warning in result.warnings)
    text = (tmp_path / "out" / "chain.md").read_text(encoding="utf-8")
    assert "```mermaid" not in text
    # content preserved, as an indented outline
    assert "- 根" in text
    for index in (0, 60, 119):
        assert f"n{index}" in text
    # a .mmd file would have no diagram to hold
    assert not list((tmp_path / "out").glob("*.mmd"))


def test_split_does_not_lose_or_duplicate_mermaid_ids(tmp_path: Path) -> None:
    root = _topic(
        "r",
        "根",
        [
            _topic(
                f"b{index}",
                f"分支{index}",
                [_topic(f"b{index}-{leaf}", f"叶{leaf}") for leaf in range(6)],
            )
            for index in range(5)
        ],
    )
    source = write_zen_xmind(tmp_path / "ids.xmind", [{"title": "S", "root": root}])
    sheet = load_document(source).sheets[0]

    graphs = build_sheet_graphs(sheet, ConvertOptions(max_nodes_per_graph=10))
    ids = [node.id for graph in graphs for node in graph.nodes]
    assert len(ids) == len(set(ids))
    covered = set().union(*(graph.scope_ids for graph in graphs))
    assert covered == set(sheet.nodes)


def test_split_large_sheets_off_keeps_one_oversized_graph(tmp_path: Path) -> None:
    root = _topic(
        "r",
        "根",
        [_topic(f"b{index}", f"分支{index}", [_topic(f"b{index}-1", "叶")]) for index in range(6)],
    )
    source = write_zen_xmind(tmp_path / "flat.xmind", [{"title": "S", "root": root}])
    sheet = load_document(source).sheets[0]

    graphs = build_sheet_graphs(
        sheet, ConvertOptions(max_nodes_per_graph=3, split_large_sheets=False)
    )

    assert len(graphs) == 1
    assert graphs[0].node_count > 3
    assert any("split_large_sheets=false" in warning for warning in graphs[0].warnings)


def test_split_large_sheets_off_leaves_a_small_map_untouched(tmp_path: Path) -> None:
    source = write_zen_xmind(
        tmp_path / "small.xmind",
        [{"title": "S", "root": _topic("r", "根", [_topic("a", "甲")])}],
    )
    sheet = load_document(source).sheets[0]

    graphs = build_sheet_graphs(sheet, ConvertOptions(split_large_sheets=False))

    assert len(graphs) == 1
    assert graphs[0].node_count == 2
    assert not graphs[0].warnings


def test_edge_budget_splits_even_when_the_node_budget_is_fine(tmp_path: Path) -> None:
    """Relationships can blow maxEdges while the node count still looks small."""
    branches = []
    relationships = []
    for index in range(2):
        leaves = [_topic(f"b{index}-{leaf}", f"叶{leaf}") for leaf in range(4)]
        branches.append(_topic(f"b{index}", f"分支{index}", leaves))
        relationships.extend(
            {
                "source": leaves[leaf]["id"],
                "target": leaves[leaf + 1]["id"],
                "title": "并列",
            }
            for leaf in range(3)
        )
    source = write_zen_xmind(
        tmp_path / "edges.xmind",
        [{"title": "S", "root": _topic("r", "根", branches), "relationships": relationships}],
    )
    sheet = load_document(source).sheets[0]

    graphs = build_sheet_graphs(sheet, ConvertOptions(max_edges_per_graph=4))

    assert len(graphs) > 1
    for graph in graphs:
        assert graph.edge_count <= 4
        assert not graph.fallback


def test_character_budget_splits_below_the_node_budget(tmp_path: Path) -> None:
    word = "很长的标题内容" * 4
    node = _topic("d", word)
    for index in range(3, 0, -1):
        node = _topic(f"d{index}", word, [node])
    source = write_zen_xmind(
        tmp_path / "chars.xmind", [{"title": "S", "root": _topic("r", word, [node])}]
    )
    sheet = load_document(source).sheets[0]
    measure = lambda graph: len(MermaidRenderer().render(graph))  # noqa: E731

    graphs = build_sheet_graphs(
        sheet, ConvertOptions(max_chars_per_graph=120), measure_chars=measure
    )

    assert len(graphs) == 1
    assert graphs[0].fallback
    assert "个字符" in graphs[0].fallback_reason


def test_fallback_list_keeps_relationships(tmp_path: Path) -> None:
    node = _topic("n9", "n9")
    for index in range(8, -1, -1):
        node = _topic(f"n{index}", f"n{index}", [node])
    source = write_zen_xmind(
        tmp_path / "rel.xmind",
        [
            {
                "title": "S",
                "root": _topic("r", "根", [node]),
                "relationships": [{"source": "n2", "target": "n5", "title": "跳过"}],
            }
        ],
    )

    result = convert_file(source, tmp_path / "out", ConvertOptions(max_nodes_per_graph=3))

    assert result.status == "success"
    text = (tmp_path / "out" / "rel.md").read_text(encoding="utf-8")
    assert "关联关系：" in text
    assert "- n2 → n5（跳过）" in text


# 4. File names Obsidian can link ----------------------------------------------
def test_sanitize_replaces_obsidian_link_characters() -> None:
    cleaned = sanitize_filename("C# [notes] ^ref")
    assert cleaned == "C＃ ［notes］ ＾ref"
    for char in "#^[]":
        assert char not in cleaned


def test_fit_filename_caps_the_assembled_name() -> None:
    long = "超长标题" * 20
    name = fit_filename(Path(f"{long} - {long} - {long}.mmd"))
    assert len(name.name.encode("utf-8")) <= 200
    assert name.suffix == ".mmd"


def test_mmd_name_stays_within_filesystem_limit(tmp_path: Path) -> None:
    """stem + sheet suffix + branch suffix used to stack into ~330 bytes."""
    title = "超长画布标题" * 10

    def _sheet(sheet_id: str, root_id: str) -> dict:
        return {
            "id": sheet_id,
            "title": title,
            "root": _topic(
                root_id,
                title,
                [
                    _topic(f"{root_id}-a", "分支甲", [_topic(f"{root_id}-a1", "甲")]),
                    _topic(f"{root_id}-b", "分支乙", [_topic(f"{root_id}-b1", "乙")]),
                ],
            ),
        }

    source = write_zen_xmind(
        tmp_path / ("map-title-" + "x" * 40 + ".xmind"),
        [_sheet("s1", "r1"), _sheet("s2", "r2")],
    )
    result = convert_file(
        source,
        tmp_path / "out",
        ConvertOptions(output_format="mmd", split_sheets=True, max_nodes_per_graph=3),
    )

    assert result.status == "success"
    names = [path.name for path in (tmp_path / "out").iterdir()]
    assert len(names) == 4  # two sheets × two branches
    for name in names:
        assert name.endswith(".mmd")
        assert len(name.encode("utf-8")) <= 200


# 5. Discovery: __MACOSX is relative to the input root -------------------------
def test_nested_macosx_directory_is_skipped(tmp_path: Path) -> None:
    keeper = write_zen_xmind(
        tmp_path / "in" / "a.xmind", [{"title": "S", "root": _topic("r", "根")}]
    )
    noise = write_zen_xmind(
        tmp_path / "in" / "__MACOSX" / "b.xmind", [{"title": "S", "root": _topic("r", "根")}]
    )
    assert keeper.exists() and noise.exists()

    found = discover_xmind_files(tmp_path / "in", recursive=True)
    assert [path.name for path in found] == ["a.xmind"]


def test_input_root_inside_macosx_still_converts(tmp_path: Path) -> None:
    source = write_zen_xmind(
        tmp_path / "__MACOSX" / "a.xmind", [{"title": "S", "root": _topic("r", "根")}]
    )
    assert discover_xmind_files(source.parent) == [source]
    assert convert_file(source, tmp_path / "out").success


# 6. The reservation must not be released before the rename --------------------
def test_reserved_target_is_replaced_without_a_backup_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "note.md"
    staged = file_writer.stage_text(target, "hello\n")

    calls: list[tuple[str, str]] = []
    real_replace = os.replace

    def _record(src: object, dst: object) -> None:
        calls.append((str(src), str(dst)))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _record)
    written = file_writer.commit_staged([staged])

    assert written == [target]
    assert target.read_text(encoding="utf-8") == "hello\n"
    # the placeholder is replaced in place: no rename to a .bak name, so the
    # target name is never free for a concurrent run
    assert [dst for _, dst in calls] == [str(target)]
    assert not list(tmp_path.glob("*.bak"))


def test_overwrite_of_an_existing_file_still_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "note.md"
    target.write_text("old\n", encoding="utf-8")
    staged = file_writer.stage_text(target, "new\n", overwrite=True)

    real_replace = os.replace

    def _fail_second(src: object, dst: object) -> None:
        if str(dst).endswith("note.md") and Path(src).suffix != ".bak":
            raise OSError("boom")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _fail_second)
    with pytest.raises(OutputWriteError):
        file_writer.commit_staged([staged])
    assert target.read_text(encoding="utf-8") == "old\n"


# 7. Version heuristic ---------------------------------------------------------
@pytest.mark.parametrize("version", ["2.27.0", "3.4.27.1", "12.0.3"])
def test_build_numbers_are_not_read_as_2026(version: str) -> None:
    assert not _VERSION_TOKEN.search(version)


@pytest.mark.parametrize("version", ["2026.1", "26.01", "v2026"])
def test_2026_release_numbers_are_detected(version: str) -> None:
    assert _VERSION_TOKEN.search(version)


# 8. CLI: no log directory before the input is known to exist ------------------
def test_missing_input_creates_no_output_tree(tmp_path: Path) -> None:
    output = tmp_path / "vault"
    code = main(["convert", "-i", str(tmp_path / "missing.xmind"), "-o", str(output)])
    assert code == 2
    assert not output.exists()


# 9. A numbered copy is reported, not silently produced -----------------------
def test_existing_output_produces_a_warning(tmp_path: Path, legacy_file: Path) -> None:
    out = tmp_path / "out"
    first = convert_file(legacy_file, out, ConvertOptions(mode="tree"))
    assert first.outputs == ["项目规划.md"]
    assert not first.warnings

    second = convert_file(legacy_file, out, ConvertOptions(mode="flow"))
    assert second.outputs == ["项目规划 (2).md"]
    assert any("已存在同名输出" in warning for warning in second.warnings)
