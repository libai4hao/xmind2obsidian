"""Markdown exporter tests: front matter, sections, id map, reproducibility."""

from __future__ import annotations

from pathlib import Path

from xmind2obsidian.core.options import ConvertOptions
from xmind2obsidian.exporters.markdown import MarkdownExporter
from xmind_fixtures import load_document


def _render(legacy_file: Path, **option_kwargs) -> str:
    options = ConvertOptions(**option_kwargs)
    document = load_document(legacy_file, options)
    return MarkdownExporter(options).render(document, legacy_file.name).text


def test_front_matter_and_title(legacy_file: Path) -> None:
    text = _render(legacy_file)

    assert text.startswith("---\n")
    assert "type: xmind-flowchart" in text
    assert f'source: "{legacy_file.name}"' in text
    assert "mode: tree" in text
    assert "direction: TD" in text
    assert "converter: xmind2obsidian" in text
    assert "# 项目规划" in text


def test_mermaid_block_and_summary(legacy_file: Path) -> None:
    text = _render(legacy_file)

    assert "```mermaid\nflowchart TD" in text
    assert "```" in text
    assert "### 转换信息" in text
    assert "- 节点数量：7" in text
    assert "- 关联关系：1" in text
    assert "- 转换模式：tree" in text


def test_id_map_contains_every_node(legacy_file: Path) -> None:
    text = _render(legacy_file)

    assert "### 节点 ID 映射" in text
    assert "| Mermaid ID | XMind ID | 节点类型 | 文本 |" in text
    rows = [line for line in text.splitlines() if line.startswith("| N")]
    assert len(rows) == 7
    assert "| N0001 | root-1 | topic | 项目规划 |" in text
    assert "| N0003 | t-2 | decision | 是否通过审核？ |" in text


def test_notes_and_extra_sections(legacy_file: Path) -> None:
    text = _render(legacy_file)

    assert "### 节点备注" in text
    assert "根节点备注" in text
    assert "### 节点附加信息" in text
    assert "标签：规划" in text
    assert "标记：priority-1" in text
    assert "链接：<https://example.com/plan>" in text


def test_id_map_can_be_disabled(legacy_file: Path) -> None:
    text = _render(legacy_file, include_id_map=False)
    assert "### 节点 ID 映射" not in text


def test_hyperlinks_are_clickable_autolinks_with_the_url_untouched() -> None:
    from xmind2obsidian.exporters.markdown import _hyperlink

    # ``_``/``~``/``#`` must survive verbatim: escaping them made the URL dead.
    assert _hyperlink("https://example.com/a_b~c#frag") == "<https://example.com/a_b~c#frag>"
    # Autolinks cannot hold whitespace or angle brackets; those degrade to text.
    assert _hyperlink("https://example.com/a b") == "https://example.com/a b"
    assert _hyperlink("https://example.com/<x>") == "https://example.com/&lt;x&gt;"
    assert _hyperlink("") == ""


def test_output_is_byte_identical_on_rerender(legacy_file: Path) -> None:
    first = _render(legacy_file)
    second = _render(legacy_file)
    assert first == second
    assert "converted_at" not in first


def test_optional_timestamp(legacy_file: Path) -> None:
    text = _render(legacy_file, include_timestamp=True)
    assert "converted_at:" in text


def test_multiple_sheets_get_their_own_section(multi_sheet_legacy: Path) -> None:
    options = ConvertOptions()
    document = load_document(multi_sheet_legacy, options)
    text = MarkdownExporter(options).render(document, multi_sheet_legacy.name).text

    assert "## 项目流程" in text
    assert "## 网络配置" in text
    assert text.count("```mermaid") == 2


def test_flow_mode_markdown_mentions_mode(legacy_file: Path) -> None:
    text = _render(legacy_file, mode="flow")
    assert "- 转换模式：flow" in text
    assert "mode: flow" in text


def test_merged_condition_metadata_is_kept(tmp_path: Path) -> None:
    from xmind_fixtures import write_zen_xmind

    file = write_zen_xmind(
        tmp_path / "merged.xmind",
        [
            {
                "title": "S",
                "root": {
                    "title": "审核",
                    "children": [
                        {
                            "title": "是否通过？",
                            "children": [
                                {
                                    "title": "是",
                                    "notes": "条件节点自己的备注",
                                    "labels": ["通过分支"],
                                    "markers": ["priority-1"],
                                    "hyperlinks": ["https://example.com/yes"],
                                    "children": [{"title": "继续处理"}],
                                }
                            ],
                        }
                    ],
                },
            }
        ],
    )

    options = ConvertOptions(mode="flow")
    document = load_document(file, options)
    text = MarkdownExporter(options).render(document, file.name).text

    assert "### 条件标签信息" in text
    assert "条件节点自己的备注" in text
    assert "通过分支" in text
    assert "priority-1" in text
    assert "https://example.com/yes" in text


def test_html_in_title_is_escaped_in_markdown(tmp_path: Path) -> None:
    from xmind_fixtures import write_zen_xmind

    file = write_zen_xmind(
        tmp_path / "html.xmind",
        [{"title": "S", "root": {"title": '<img src=x onerror="alert(1)">'}}],
    )

    text = MarkdownExporter(ConvertOptions()).render(load_document(file), file.name).text

    assert "&lt;img" in text
    assert '<img src=x onerror="alert(1)">' not in text


def test_existing_backslash_cannot_reactivate_heading_syntax() -> None:
    from xmind2obsidian.exporters.markdown import _escape_inline

    assert _escape_inline(r"\#tag") == r"\\\#tag"


def test_filename_code_span_uses_a_safe_delimiter(legacy_file: Path) -> None:
    source_name = "a`b [[Secret]] #tag.xmind"

    text = MarkdownExporter(ConvertOptions()).render(load_document(legacy_file), source_name).text

    assert "``a`b [[Secret]] #tag.xmind``" in text
    assert "- 原始文件：``a`b [[Secret]] #tag.xmind``" in text


def test_split_graph_root_metadata_lists_every_mermaid_id(tmp_path: Path) -> None:
    from xmind2obsidian.adapters.base import RawDocument, RawSheet, RawTopic
    from xmind2obsidian.core.graph_builder import build_sheet_graphs
    from xmind2obsidian.core.normalizer import Normalizer

    root = RawTopic(
        title="根",
        notes="根备注",
        labels=["根标签"],
        children=[
            RawTopic(
                title=f"分支{index}",
                children=[RawTopic(title=f"节点{index}-{child}") for child in range(6)],
            )
            for index in range(3)
        ],
    )
    options = ConvertOptions(split_large_sheets=True, max_nodes_per_graph=8)
    document = Normalizer().normalize(
        RawDocument(
            source_path="split.xmind",
            source_format="xmind8",
            sheets=[RawSheet(title="S", root=root)],
        )
    )
    graphs = build_sheet_graphs(document.sheets[0], options)
    root_ids = [
        node.id
        for graph in graphs
        for node in graph.nodes
        if node.internal_id == document.sheets[0].root_id
    ]
    assert len(root_ids) == 3

    text = MarkdownExporter(options).render(document, "split.xmind").text
    notes = text.split("### 节点备注", 1)[1].split("### 节点附加信息", 1)[0]
    extra = text.split("### 节点附加信息", 1)[1].split("### 节点 ID 映射", 1)[0]

    for mermaid_id in root_ids:
        assert mermaid_id in notes
        assert mermaid_id in extra


def test_yaml_string_escapes_quotes_backslashes_and_control_characters() -> None:
    import json

    from xmind2obsidian.exporters.markdown import _yaml_string

    value = 'quote " slash \\ line\nnext\ttab\rcarriage'
    encoded = _yaml_string(value)

    assert json.loads(encoded) == value
    assert "\\n" in encoded
    assert "\\t" in encoded
    assert "\\r" in encoded


def test_yaml_string_escapes_c1_and_line_separators_yaml_would_fold() -> None:
    import json

    from xmind2obsidian.exporters.markdown import _yaml_string

    # NEL (U+0085) and LS/PS are line breaks for YAML readers, and the rest of
    # the C1 range is not printable there: none may survive as a literal char.
    value = "del:\x7f c1:\x9f nel:\x85 ls:\u2028 ps:\u2029"
    encoded = _yaml_string(value)

    assert json.loads(encoded) == value
    assert all(character not in encoded for character in "\x7f\x9f\x85\u2028\u2029")
    assert "\\u0085" in encoded and "\\u2028" in encoded


def test_inline_and_note_text_neutralise_emphasis_and_strikethrough() -> None:
    from xmind2obsidian.exporters.markdown import _escape_inline, _escape_note

    source = "*bold* _italic_ ~~strike~~ a_b_c"

    inline = _escape_inline(source)
    note = _escape_note(source)

    assert r"\*bold\*" in inline
    assert r"\_italic\_" in inline
    assert r"\~\~strike\~\~" in inline
    assert "a_b_c" in inline
    assert r"\*bold\*" in note
    assert r"\_italic\_" in note
    assert r"\~\~strike\~\~" in note
    assert "a_b_c" in note
