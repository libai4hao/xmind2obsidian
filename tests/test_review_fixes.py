"""Regression tests for the findings of the second code review (2026-11-29)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from xmind2obsidian import ConvertOptions, convert_file
from xmind2obsidian.adapters import archive as archive_module
from xmind2obsidian.adapters import parse_xmind
from xmind2obsidian.cli import main
from xmind2obsidian.core.errors import InvalidInputError, ParseError, UnsupportedFormatError
from xmind2obsidian.core.graph_builder import build_sheet_graphs
from xmind2obsidian.core.normalizer import Normalizer
from xmind2obsidian.core.rule_engine import RuleEngine
from xmind2obsidian.exporters.markdown import _escape_note, _escape_text
from xmind2obsidian.exporters.mermaid import MermaidRenderer
from xmind2obsidian.infrastructure.config import load_config
from xmind2obsidian.infrastructure.discovery import discover_xmind_files
from xmind_fixtures import write_zen_xmind


def _two_same_title_sheets(path: Path) -> Path:
    return write_zen_xmind(
        path,
        [
            {"id": "s1", "title": "同名", "root": {"id": "a", "title": "第一张"}},
            {"id": "s2", "title": "同名", "root": {"id": "b", "title": "第二张"}},
        ],
    )


# --------------------------------------------------------------- output paths
def test_same_title_sheets_do_not_overwrite_each_other(tmp_path: Path) -> None:
    source = _two_same_title_sheets(tmp_path / "dup.xmind")
    out = tmp_path / "out"
    result = convert_file(source, out, ConvertOptions(split_sheets=True, overwrite=True))

    assert result.success
    assert len(result.outputs) == len(set(result.outputs)) == 2
    texts = [(out / name).read_text(encoding="utf-8") for name in result.outputs]
    assert any("第一张" in text for text in texts)
    assert any("第二张" in text for text in texts)
    assert any("输出文件名冲突" in warning for warning in result.warnings)


def test_rename_never_clobbers_a_file_that_already_exists(tmp_path: Path) -> None:
    source = _two_same_title_sheets(tmp_path / "dup.xmind")
    out = tmp_path / "out"
    out.mkdir()
    sentinel = out / "dup - 同名 (2).md"
    sentinel.write_text("哨兵-用户原有内容", encoding="utf-8")

    result = convert_file(source, out, ConvertOptions(split_sheets=True, overwrite=True))

    assert sentinel.read_text(encoding="utf-8") == "哨兵-用户原有内容"
    assert len(set(result.outputs)) == 2


def test_batch_level_same_names_stay_separate(tmp_path: Path) -> None:
    for sub in ("a", "b"):
        write_zen_xmind(
            tmp_path / "src" / sub / "same.xmind",
            [{"id": "s", "title": "S", "root": {"id": "r", "title": sub}}],
        )
    from xmind2obsidian.application import convert_directory

    batch = convert_directory(
        tmp_path / "src",
        tmp_path / "out",
        ConvertOptions(recursive=True, overwrite=True, preserve_subdirs=False),
    )

    outputs = [name for result in batch.results for name in result.outputs]
    assert len(outputs) == len(set(outputs)) == 2
    assert sorted((tmp_path / "out").glob("*.md"))
    assert any(
        "输出文件名冲突" in warning for result in batch.results for warning in result.warnings
    )


def test_failed_commit_rolls_back_overwritten_files(tmp_path: Path, legacy_file: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "项目规划.md").write_text("原始内容-勿覆盖", encoding="utf-8")
    (out / "项目规划.mmd").mkdir()

    result = convert_file(legacy_file, out, ConvertOptions(output_format="both", overwrite=True))

    assert not result.success
    assert (out / "项目规划.md").read_text(encoding="utf-8") == "原始内容-勿覆盖"


# ------------------------------------------------------------------- mermaid
def test_backtick_in_title_is_escaped_for_mermaid(tmp_path: Path) -> None:
    file = write_zen_xmind(
        tmp_path / "tick.xmind",
        [{"id": "s", "title": "S", "root": {"id": "r", "title": "`code` 起"}}],
    )
    document = Normalizer(rules=RuleEngine(ConvertOptions().rules)).normalize(parse_xmind(file))
    graph = build_sheet_graphs(document.sheets[0], ConvertOptions())[0]
    text = MermaidRenderer().render(graph)

    assert "#96;code#96; 起" in text
    assert "`" not in text.splitlines()[-1]


def test_edge_label_is_quoted_and_specials_survive() -> None:
    from xmind2obsidian.core.graph_builder import Graph, GraphEdge, GraphNode
    from xmind2obsidian.core.models import NodeType

    graph = Graph(
        sheet_id="s",
        sheet_title="S",
        block_title="",
        direction="TD",
        nodes=[
            GraphNode("N0001", "n1", "r", "甲", NodeType.START, "rect", 0),
            GraphNode("N0002", "n2", "c", "乙", NodeType.END, "rect", 1),
        ],
        edges=[GraphEdge(source="N0001", target="N0002", label="确认(A){x}", style="dashed")],
    )
    text = MermaidRenderer().render(graph)

    assert '-.->|"确认(A){x}"|' in text


# --------------------------------------------------------------------- notes
def test_escape_text_keeps_readable_ampersands() -> None:
    assert _escape_text("A&B") == "A&B"
    assert _escape_text("&lt;script&gt;") == "&amp;lt;script&amp;gt;"
    assert _escape_text("&amp;") == "&amp;"
    assert _escape_text("<b>") == "&lt;b&gt;"


def test_escape_note_neutralises_block_level_syntax() -> None:
    escaped = _escape_note("前\n---\n| a | b |\n#tag [[x]]\n```\n*斜体*")
    lines = escaped.splitlines()

    assert "\\---" in lines[1]
    assert lines[2].startswith("\\|")
    assert "\\#tag" in lines[3]
    assert "\\[\\[x\\]\\]" in lines[3]
    assert "\\`\\`\\`" in lines[4]
    assert "\\*斜体\\*" in lines[5]


def test_note_with_block_rule_does_not_become_a_heading(tmp_path: Path) -> None:
    source = write_zen_xmind(
        tmp_path / "note.xmind",
        [
            {
                "id": "s",
                "title": "N",
                "root": {"id": "r", "title": "根", "notes": "第一行\n---\n尾部"},
            }
        ],
    )
    convert_file(source, tmp_path / "out", ConvertOptions())
    text = (tmp_path / "out" / "note.md").read_text(encoding="utf-8")

    assert "第一行\n  \\---\n  尾部" in text


# -------------------------------------------------------------- xmind 8 / zen
LEGACY_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"><sheet id="s1"><title>B</title>'
    '<topic id="r"><title>根</title><children><topics type="attached">'
    '<topic id="c1"><title>甲</title></topic>'
    '</topics><topics type="summary"><topic id="sum1"><title>小结</title></topic></topics>'
    "</children>"
    '<summaries><summary id="sm1" range="(0,2)" topicId="sum1"/></summaries>'
    '<boundaries><boundary id="bd1" range="(0,1)"/></boundaries>'
    "</topic></sheet></xmap-content>"
)


def test_xmind8_boundaries_and_summaries_are_reported_once(tmp_path: Path) -> None:
    path = tmp_path / "legacy8.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("content.xml", LEGACY_XML)

    document = parse_xmind(path)

    assert any("1 个 boundary" in warning for warning in document.warnings)
    assert any("1 个 summary" in warning for warning in document.warnings)
    assert [child.title for child in document.sheets[0].root.children] == ["甲"]


def test_xmind8_leaf_boundary_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "leaf.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "content.xml",
            '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"><sheet id="s"><title>S</title>'
            '<topic id="r"><title>根</title><boundaries><boundary id="b"/></boundaries></topic>'
            "</sheet></xmap-content>",
        )

    assert any("1 个 boundary" in warning for warning in parse_xmind(path).warnings)


def test_zen_topic_boundaries_are_reported(tmp_path: Path) -> None:
    content = json.dumps(
        [
            {
                "id": "s1",
                "title": "Z",
                "rootTopic": {
                    "id": "r",
                    "title": "根",
                    "boundaries": [{"id": "b1", "range": "master"}],
                },
            }
        ]
    )
    path = write_zen_xmind(tmp_path / "zb.xmind", [], raw_content=content)

    assert any("1 个 boundary" in warning for warning in parse_xmind(path).warnings)


def test_parser_warnings_reach_the_note(tmp_path: Path) -> None:
    source = write_zen_xmind(
        tmp_path / "w.xmind",
        [
            {
                "id": "s1",
                "title": "W",
                "root": {
                    "id": "r",
                    "title": "根",
                    "children": [{"id": "c", "title": "子"}],
                    "detached_children": [{"id": "d", "title": "游离"}],
                },
            }
        ],
    )
    result = convert_file(source, tmp_path / "out", ConvertOptions())
    text = (tmp_path / "out" / "w.md").read_text(encoding="utf-8")

    assert "## 转换警告" in text
    assert "已忽略 1 个 detached" in text
    assert any("detached" in warning for warning in result.warnings)


# ----------------------------------------------------------------- dtd / zip
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_doctype_is_rejected_in_any_encoding(tmp_path: Path, encoding: str) -> None:
    xml = (
        f'<?xml version="1.0" encoding="{encoding}"?>'
        '<!DOCTYPE a [<!ENTITY e "BOOM">]>'
        '<xmap-content><sheet id="s"><title>S</title>'
        '<topic id="r"><title>&e;</title></topic></sheet></xmap-content>'
    )
    path = tmp_path / "evil.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("content.xml", xml.encode(encoding))

    with pytest.raises(ParseError, match="DTD"):
        parse_xmind(path)


def test_doctype_text_inside_cdata_is_not_rejected(tmp_path: Path) -> None:
    path = tmp_path / "cdata.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "content.xml",
            '<?xml version="1.0" encoding="UTF-8"?><xmap-content><sheet id="s"><title>S</title>'
            '<topic id="r"><title><![CDATA[教程：<!DOCTYPE html>]]></title></topic>'
            "</sheet></xmap-content>",
        )

    assert parse_xmind(path).sheets[0].root.title == "教程：<!DOCTYPE html>"


def test_manifest_size_limit_is_enforced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "big-manifest.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "content.json",
            json.dumps([{"id": "s", "title": "S", "rootTopic": {"id": "r", "title": "根"}}]),
        )
        archive.writestr("metadata.json", json.dumps({"creator": {"version": "12.0.0"}}))
        archive.writestr("manifest.json", json.dumps({"padding": "x" * 30}))
    monkeypatch.setattr(archive_module, "MAX_ENTRY_BYTES", 8)

    with pytest.raises(UnsupportedFormatError, match="过大"):
        parse_xmind(path)


def test_archive_is_opened_twice_per_file(tmp_path: Path) -> None:
    path = write_zen_xmind(
        tmp_path / "count.xmind", [{"id": "s", "title": "S", "root": {"id": "r", "title": "根"}}]
    )
    counter = {"n": 0}
    real = zipfile.ZipFile

    class CountingZip(real):
        def __init__(self, *args, **kwargs):
            counter["n"] += 1
            super().__init__(*args, **kwargs)

    import zipfile as zipfile_module

    zipfile_module.ZipFile = CountingZip
    try:
        parse_xmind(path)
    finally:
        zipfile_module.ZipFile = real

    assert counter["n"] == 2


# --------------------------------------------------------- format / config
def test_metadata_with_2026_in_a_name_is_not_the_2026_flavour(tmp_path: Path) -> None:
    path = tmp_path / "flavour.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "content.json",
            json.dumps([{"id": "s", "title": "X", "rootTopic": {"id": "r", "title": "根"}}]),
        )
        archive.writestr(
            "metadata.json",
            json.dumps(
                {
                    "creator": {"name": "XMind", "version": "12.0.0"},
                    "filename": "报告-2026-01",
                }
            ),
        )

    assert parse_xmind(path).source_format == "xmind_zen"


def test_explicit_2026_version_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "v26.xmind"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "content.json",
            json.dumps([{"id": "s", "title": "X", "rootTopic": {"id": "r", "title": "根"}}]),
        )
        archive.writestr("metadata.json", json.dumps({"creator": {"version": "26.01"}}))

    assert parse_xmind(path).source_format == "xmind_2026"


def test_unknown_config_keys_are_collected(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text('[convert]\nmax_nodes = 42\n\n[logging]\nlevel = "INFO"\n', encoding="utf-8")

    loaded = load_config(config)

    assert loaded.options.max_nodes_per_graph == ConvertOptions().max_nodes_per_graph
    assert loaded.unknown_keys == ("convert.max_nodes",)


def test_cli_reports_unknown_config_key(
    tmp_path: Path, legacy_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("[convert]\nmax_nodes = 42\n", encoding="utf-8")

    code = main(
        ["convert", "-i", str(legacy_file), "-o", str(tmp_path / "out"), "--config", str(config)]
    )

    assert code == 0
    assert "convert.max_nodes" in capsys.readouterr().err


# ------------------------------------------------------- discovery / exit code
def test_discovery_skips_os_noise(tmp_path: Path) -> None:
    real = write_zen_xmind(
        tmp_path / "ok.xmind", [{"id": "s", "title": "S", "root": {"id": "r", "title": "根"}}]
    )
    (tmp_path / "._ok.xmind").write_bytes(b"\x00\x05\x16\x07resource fork")
    (tmp_path / "~$ok.xmind").write_bytes(b"lock")
    macos = tmp_path / "__MACOSX"
    macos.mkdir()
    (macos / "hidden.xmind").write_bytes(b"x")

    assert discover_xmind_files(tmp_path) == [real]


def test_empty_input_directory_exits_with_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    code = main(["convert", "-i", str(empty), "-o", str(tmp_path / "out")])

    assert code == 2
    assert "没有可转换的 .xmind 文件" in capsys.readouterr().err


# ---------------------------------------------------------------- file writer
def test_deep_nesting_is_supported(tmp_path: Path) -> None:
    depth = 1500
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"><sheet id="s"><title>深</title>',
        '<topic id="t0"><title>根</title>',
    ]
    for index in range(1, depth):
        parts.append(
            f'<children><topics type="attached"><topic id="t{index}"><title>层{index}</title>'
        )
    parts.append("</topic></topics></children>" * (depth - 1))
    parts.append("</topic></sheet></xmap-content>")
    source = tmp_path / "deep.xmind"
    with zipfile.ZipFile(source, "w") as zf:
        zf.writestr("content.xml", "".join(parts))

    result = convert_file(source, tmp_path / "out")

    assert result.status == "success"
    assert result.nodes == depth
    assert result.outputs == ["deep.md"]


def test_discard_staged_removes_reserved_placeholder(tmp_path: Path) -> None:
    from xmind2obsidian.infrastructure import file_writer

    staged = file_writer.stage_text(tmp_path / "new.md", "content")
    assert (tmp_path / "new.md").exists()

    file_writer.discard_staged([staged])

    assert not (tmp_path / "new.md").exists()
    assert not staged.temp.exists()


def test_commit_failure_restores_the_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.infrastructure import file_writer

    target = tmp_path / "keep.md"
    target.write_text("OLD", encoding="utf-8")
    real_replace = file_writer.os.replace

    def failing_replace(src, dst):
        if str(src).endswith(".tmp"):
            raise OSError("simulated replace failure")
        return real_replace(src, dst)

    monkeypatch.setattr(file_writer.os, "replace", failing_replace)
    with pytest.raises(file_writer.OutputWriteError):
        file_writer.atomic_write_text(target, "NEW", overwrite=True)

    assert target.read_text(encoding="utf-8") == "OLD"


def test_stage_text_reserves_a_free_name_under_concurrency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.infrastructure import file_writer

    real_reserve = file_writer._reserve
    calls = {"n": 0}

    def racing_reserve(path):
        calls["n"] += 1
        if calls["n"] == 1:
            path.write_text("other writer", encoding="utf-8")
            raise FileExistsError
        return real_reserve(path)

    monkeypatch.setattr(file_writer, "_reserve", racing_reserve)
    staged = file_writer.stage_text(tmp_path / "note.md", "mine")

    assert staged.target.name == "note (2).md"
    assert staged.target.read_text(encoding="utf-8") == ""  # reserved, not yet committed


# ------------------------------------------- third-party patch (2026-11-29)

STUB_XML = (
    '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"><sheet id="x">'
    '<title>S</title><topic id="t"><title>stub</title></topic></sheet></xmap-content>'
)


def test_content_json_wins_over_stub_content_xml(tmp_path: Path) -> None:
    path = tmp_path / "a.xmind"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "content.json",
            json.dumps([{"id": "s", "title": "S", "rootTopic": {"id": "r", "title": "real"}}]),
        )
        zf.writestr("content.xml", STUB_XML)
    doc = parse_xmind(path)
    assert doc.sheets[0].root.title == "real"
    assert doc.source_format != "xmind8"


def test_corrupt_json_falls_back_to_content_xml(tmp_path: Path) -> None:
    path = tmp_path / "a.xmind"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("content.json", "{not json")
        zf.writestr("content.xml", STUB_XML)
    doc = parse_xmind(path)
    assert doc.sheets[0].root.title == "stub"
    assert doc.source_format == "xmind8"
    assert any("回退" in warning for warning in doc.warnings)


def test_obsidian_syntax_is_defused_outside_mermaid(tmp_path: Path) -> None:
    root = {"id": "r", "title": "[[Secret]] #todo %%c", "notes": "a\n```\nb"}
    path = write_zen_xmind(tmp_path / "a.xmind", [{"id": "s", "title": "S", "root": root}])
    assert convert_file(path, tmp_path / "out", ConvertOptions()).success
    text = (tmp_path / "out" / "a.md").read_text(encoding="utf-8")
    body = text.split("### 节点 ID 映射", 1)[1]
    assert "[[Secret]]" not in body
    assert "#todo" not in body.replace("\\#todo", "")
    assert "%%c" not in body.replace("\\%\\%c", "")
    assert "\n  ```" not in body


def test_identical_rerun_creates_no_duplicate(tmp_path: Path) -> None:
    path = write_zen_xmind(
        tmp_path / "a.xmind", [{"id": "s", "title": "S", "root": {"id": "r", "title": "x"}}]
    )
    for _ in range(3):
        assert convert_file(path, tmp_path / "out", ConvertOptions()).success
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["a.md"]


def test_invalid_marker_type_rejected(tmp_path: Path) -> None:
    cfg = tmp_path / "c.toml"
    cfg.write_text('[rules.marker_type_map]\n"p1" = "descision"\n', encoding="utf-8")
    with pytest.raises(InvalidInputError):
        load_config(cfg)


def test_code_span_filename_keeps_plain_brackets(tmp_path: Path) -> None:
    path = write_zen_xmind(
        tmp_path / "a[b].xmind", [{"id": "s", "title": "S", "root": {"id": "r", "title": "x"}}]
    )
    assert convert_file(path, tmp_path / "out", ConvertOptions()).success
    # The source name is quoted verbatim in the note; only the *output* file name
    # swaps the bracket for its full-width form so the note stays linkable.
    text = (tmp_path / "out" / "a［b］.md").read_text(encoding="utf-8")
    assert "`a[b].xmind`" in text
    assert "- 原始文件：`a[b].xmind`" in text


def test_identical_rerun_with_crlf_content(tmp_path: Path) -> None:
    from xmind2obsidian.infrastructure.file_writer import atomic_write_text

    target = tmp_path / "c.md"
    for _ in range(3):
        atomic_write_text(target, "a\r\nb\n")
    assert [p.name for p in tmp_path.iterdir()] == ["c.md"]


@pytest.mark.parametrize("overwrite", [False, True])
def test_cli_reserves_report_path_from_json_ir_output(tmp_path: Path, overwrite: bool) -> None:
    source = write_zen_xmind(
        tmp_path / "conversion-report.xmind",
        [{"id": "s", "title": "S", "root": {"id": "r", "title": "根"}}],
    )
    out = tmp_path / "out"
    args = ["convert", "-i", str(source), "-o", str(out), "--format", "json"]
    if overwrite:
        args.append("--overwrite")

    for _ in range(2):
        code = main(args)
        assert code == 0

    assert sorted(path.name for path in out.iterdir() if path.is_file()) == [
        "conversion-report (2).json",
        "conversion-report.json",
    ]
    report = json.loads((out / "conversion-report.json").read_text(encoding="utf-8"))
    ir = json.loads((out / "conversion-report (2).json").read_text(encoding="utf-8"))
    assert report["total_files"] == 1
    assert "sheets" in ir


def test_long_split_sheet_names_fit_portable_output_budgets(tmp_path: Path) -> None:
    source_name = "😀" * 40
    sheet_name = "😀" * 90
    source = write_zen_xmind(
        tmp_path / f"{source_name}.xmind",
        [
            {"id": "s1", "title": sheet_name, "root": {"id": "r1", "title": "根一"}},
            {"id": "s2", "title": sheet_name, "root": {"id": "r2", "title": "根二"}},
        ],
    )

    result = convert_file(source, tmp_path / "out", ConvertOptions(split_sheets=True))

    assert result.success, result.error
    assert len(result.outputs) == 2
    for output in result.outputs:
        name = Path(output).name
        assert len(name.encode("utf-8")) <= 226
        assert len(name.encode("utf-16-le")) // 2 <= 226
