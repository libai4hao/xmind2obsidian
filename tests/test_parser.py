"""Adapter tests: container detection, both XMind flavours, failure modes."""

from __future__ import annotations

import json
import sys
import types
import zipfile
from pathlib import Path

import pytest

from xmind2obsidian.adapters import detect_format, parse_xmind
from xmind2obsidian.adapters.utils import html_to_text
from xmind2obsidian.adapters.xmind_zen import XMindZenAdapter
from xmind2obsidian.adapters.xmindparser_adapter import XMindParserLibAdapter
from xmind2obsidian.core.errors import (
    CorruptedFileError,
    InputNotFoundError,
    InvalidInputError,
    ParseError,
    UnsafeContentError,
    UnsupportedFormatError,
)
from xmind_fixtures import PROJECT_ROOT, write_legacy_xmind, write_zen_xmind


def test_detects_xmind8(legacy_file: Path) -> None:
    assert detect_format(legacy_file).value == "xmind8"


def test_detects_xmind_zen(zen_file: Path) -> None:
    assert detect_format(zen_file).value == "xmind_zen"


def test_detects_xmind_2026(tmp_path: Path) -> None:
    file = write_zen_xmind(
        tmp_path / "2026.xmind",
        [{"title": "S", "root": {"title": "根", "children": [{"title": "子"}]}}],
        creator_version="2026.1.0",
    )
    assert detect_format(file).value == "xmind_2026"


def test_legacy_parse_structure(legacy_file: Path) -> None:
    document = parse_xmind(legacy_file)

    assert document.source_format == "xmind8"
    assert len(document.sheets) == 1
    sheet = document.sheets[0]
    assert sheet.title == "项目流程"
    assert sheet.root.title == "项目规划"
    assert [child.title for child in sheet.root.children] == ["需求分析", "是否通过审核？"]
    assert sheet.root.notes == "根节点备注"
    assert sheet.root.labels == ["规划"]
    assert sheet.root.markers == ["priority-1"]
    assert sheet.root.hyperlinks == ["https://example.com/plan"]
    assert len(sheet.relationships) == 1
    assert sheet.relationships[0].source_id == "t-1"
    assert sheet.relationships[0].target_id == "t-2"
    assert sheet.relationships[0].title == "前置"


def test_zen_parse_structure(zen_file: Path) -> None:
    document = parse_xmind(zen_file)

    assert document.source_format == "xmind_zen"
    sheet = document.sheets[0]
    assert sheet.title == "项目流程"
    assert sheet.root.title == "项目规划"
    assert sheet.root.markers == ["priority-1"]
    assert sheet.root.labels == ["规划"]
    assert [child.title for child in sheet.root.children] == ["需求分析", "是否通过审核？"]
    assert sheet.relationships[0].title == "前置"


def test_zen_rich_text_notes_are_plain_text(tmp_path: Path) -> None:
    file = write_zen_xmind(
        tmp_path / "notes.xmind",
        [
            {
                "title": "S",
                "root": {
                    "title": "根",
                    "notes_html": "<html><body>第一行<br/>第二行 &amp; 补充</body></html>",
                },
            }
        ],
    )
    document = parse_xmind(file)
    assert document.sheets[0].root.notes == "第一行\n第二行 & 补充"


def test_legacy_rich_text_notes_are_plain_text(tmp_path: Path) -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"><sheet id="s">'
        '<title>S</title><topic id="r"><title>根</title><notes><html>'
        "&lt;p&gt;第一行&lt;br/&gt;第二行 &amp;amp; 补充&lt;/p&gt;"
        "</html></notes></topic></sheet></xmap-content>"
    )
    file = tmp_path / "legacy-notes.xmind"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("content.xml", xml)

    document = parse_xmind(file)

    assert document.sheets[0].root.notes == "第一行\n第二行 & 补充"


def test_zen_detached_topics_are_reported(tmp_path: Path) -> None:
    file = write_zen_xmind(
        tmp_path / "detached.xmind",
        [
            {
                "title": "S",
                "root": {
                    "title": "根",
                    "children": [{"title": "正常子节点"}],
                    "detached_children": [{"title": "自由主题"}],
                },
            }
        ],
    )
    document = parse_xmind(file)
    assert any("detached" in warning for warning in document.warnings)
    assert [child.title for child in document.sheets[0].root.children] == ["正常子节点"]


def test_multi_sheet_is_preserved(multi_sheet_legacy: Path) -> None:
    document = parse_xmind(multi_sheet_legacy)
    assert [sheet.title for sheet in document.sheets] == ["项目流程", "网络配置"]
    assert document.sheets[1].root.title == "网络配置"


def test_corrupted_zip_is_classified(tmp_path: Path) -> None:
    file = tmp_path / "broken.xmind"
    file.write_bytes(b"this is not a zip archive")
    with pytest.raises(CorruptedFileError):
        parse_xmind(file)


def test_archive_without_content_is_unsupported(tmp_path: Path) -> None:
    file = tmp_path / "empty.xmind"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"file-entries": {}}))
    with pytest.raises(UnsupportedFormatError):
        parse_xmind(file)


def test_encrypted_legacy_is_unsupported(tmp_path: Path) -> None:
    file = tmp_path / "encrypted.xmind"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("content.xml", "<xmap-content/>")
        archive.writestr(
            "META-INF/manifest.xml",
            '<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">'
            '<encryption-data checksum-algorithm="SHA1"/></manifest>',
        )
    with pytest.raises(UnsupportedFormatError, match="加密"):
        parse_xmind(file)


def test_broken_json_is_parse_error(tmp_path: Path) -> None:
    file = write_zen_xmind(tmp_path / "broken-json.xmind", [], raw_content="{not json")
    with pytest.raises(ParseError):
        parse_xmind(file)


def test_legacy_summary_and_boundary_are_counted(tmp_path: Path) -> None:
    file = tmp_path / "special.xmind"
    payload = (
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0">'
        '<sheet id="s"><title>S</title>'
        '<topic id="r"><title>根</title><children>'
        '<summary><topic id="sum"><title>汇总</title></topic></summary>'
        "<boundary/>"
        "</children></topic></sheet></xmap-content>"
    )
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", payload)

    document = parse_xmind(file)
    assert any("summary" in warning for warning in document.warnings)
    assert any("boundary" in warning for warning in document.warnings)


def test_legacy_dtd_entity_is_rejected(tmp_path: Path) -> None:
    file = tmp_path / "entity.xmind"
    payload = (
        '<!DOCTYPE content [<!ENTITY a "0123456789">]>'
        '<content><sheet id="s"><topic id="r"><title>&a;</title></topic></sheet></content>'
    )
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", payload)

    with pytest.raises(ParseError, match="DTD|实体"):
        parse_xmind(file)


def test_auto_never_falls_back_for_dtd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "entity.xmind"
    payload = '<!DOCTYPE content [<!ENTITY a "0123456789">]><content/>'
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", payload)

    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: True))

    def refuse(self: XMindParserLibAdapter, path: Path) -> None:
        raise AssertionError("DTD 文件不应交给第三方解析器")

    monkeypatch.setattr(XMindParserLibAdapter, "parse", refuse)
    with pytest.raises(ParseError, match="DTD|实体"):
        parse_xmind(file)


def test_missing_input_raises(legacy_file: Path) -> None:
    with pytest.raises(InputNotFoundError):
        parse_xmind(legacy_file.with_name("missing.xmind"))


def test_non_xmind_suffix_is_rejected(tmp_path: Path) -> None:
    file = tmp_path / "note.txt"
    file.write_text("hello", encoding="utf-8")
    with pytest.raises(InvalidInputError):
        parse_xmind(file)


def test_empty_sheet_list_is_parse_error(tmp_path: Path) -> None:
    file = write_zen_xmind(tmp_path / "no-sheet.xmind", [])
    with pytest.raises(ParseError):
        parse_xmind(file)


def test_legacy_root_without_topic_is_skipped(tmp_path: Path) -> None:
    file = write_legacy_xmind(tmp_path / "no-root.xmind", [{"title": "空", "root": {"title": ""}}])
    document = parse_xmind(file)
    assert document.sheets[0].root.title == ""


@pytest.mark.skipif(
    XMindParserLibAdapter.available(), reason="xmindparser 已安装，缺失分支无法测试"
)
def test_xmindparser_backend_requires_installation(legacy_file: Path) -> None:
    with pytest.raises(UnsupportedFormatError, match="xmindparser"):
        parse_xmind(legacy_file, backend="xmindparser")


@pytest.mark.skipif(not XMindParserLibAdapter.available(), reason="未安装 xmindparser")
def test_xmindparser_backend_parses(legacy_file: Path) -> None:
    document = parse_xmind(legacy_file, backend="xmindparser")
    sheet = document.sheets[0]
    assert sheet.root.title == PROJECT_ROOT["title"]
    assert [child.title for child in sheet.root.children] == [
        child["title"] for child in PROJECT_ROOT["children"]
    ]
    decision = sheet.root.children[1]
    assert [child.title for child in decision.children] == ["是", "否"]


def test_xmindparser_adapter_with_fake_library(
    legacy_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = types.ModuleType("xmindparser")
    fake.config = {}
    fake.xmind_to_dict = lambda _path: [
        {
            "id": "s1",
            "title": "Sheet 1",
            "topic": {
                "id": "r",
                "title": "根",
                "note": "备注",
                "labels": ["标签", ""],
                "markers": [{"markerId": "priority-1"}, "", "star"],
                "hyperlink": "https://example.com",
                "boundaries": [{"id": "b1"}, {"id": "b2"}],
                "summaries": [{"id": "sm1"}],
                "children": {
                    "attached": [
                        {
                            "id": "c1",
                            "title": "子",
                            "children": {"attached": [{"id": "c2", "title": "孙"}]},
                        },
                        42,
                    ],
                    "detached": [{"id": "d1"}],
                    "summary": [{"id": "sm2"}],
                },
            },
            "relationships": [
                {"end1": "r", "end2": "c1", "title": "关联"},
                {"end1": "r"},
            ],
        }
    ]
    monkeypatch.setitem(sys.modules, "xmindparser", fake)
    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: True))

    document = XMindParserLibAdapter().parse(legacy_file)

    sheet = document.sheets[0]
    assert sheet.title == "Sheet 1"
    assert sheet.root.title == "根"
    assert sheet.root.notes == "备注"
    assert sheet.root.labels == ["标签"]
    assert sheet.root.markers == ["priority-1", "star"]
    assert sheet.root.hyperlinks == ["https://example.com"]
    assert [child.title for child in sheet.root.children] == ["子"]
    assert sheet.root.children[0].children[0].title == "孙"
    assert [relationship.title for relationship in sheet.relationships] == ["关联"]
    joined = " ".join(document.warnings)
    assert "2 个 boundary" in joined
    assert "2 个 summary" in joined
    assert "1 个 detached" in joined
    assert "1 个 异常结构" in joined


def test_xmindparser_adapter_rejects_empty_output(
    legacy_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = types.ModuleType("xmindparser")
    fake.config = {}
    fake.xmind_to_dict = lambda _path: []
    monkeypatch.setitem(sys.modules, "xmindparser", fake)
    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: True))

    with pytest.raises(ParseError, match="没有可转换的 Sheet"):
        XMindParserLibAdapter().parse(legacy_file)


def test_xmindparser_adapter_wraps_library_errors(
    legacy_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = types.ModuleType("xmindparser")
    fake.config = {}
    fake.xmind_to_dict = lambda _path: (_ for _ in ()).throw(RuntimeError("boom"))
    monkeypatch.setitem(sys.modules, "xmindparser", fake)
    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: True))

    with pytest.raises(ParseError, match="xmindparser 解析失败"):
        XMindParserLibAdapter().parse(legacy_file)


def test_xmindparser_detect_format_falls_back_to_none(
    legacy_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters import archive as archive_module

    def broken(_path):
        raise RuntimeError("bad archive")

    monkeypatch.setattr(archive_module, "inspect_archive", broken)
    assert XMindParserLibAdapter().detect_format(legacy_file) is None


@pytest.mark.parametrize("labels", [7, "oops"])
def test_zen_malformed_labels_are_ignored_with_warning(tmp_path: Path, labels: object) -> None:
    content = json.dumps(
        [
            {
                "id": "s",
                "title": "S",
                "rootTopic": {"id": "r", "title": "根", "labels": labels},
            }
        ]
    )
    file = write_zen_xmind(tmp_path / "labels.xmind", [], raw_content=content)

    document = parse_xmind(file)

    assert document.sheets[0].root.labels == []
    assert any("labels" in warning for warning in document.warnings)


@pytest.mark.parametrize("relationships", ["bad", [42, {"end1Id": "r"}]])
def test_zen_malformed_relationships_are_reported(tmp_path: Path, relationships: object) -> None:
    content = json.dumps(
        [
            {
                "id": "s",
                "title": "S",
                "rootTopic": {"id": "r", "title": "根"},
                "relationships": relationships,
            }
        ]
    )
    file = write_zen_xmind(tmp_path / "relationships.xmind", [], raw_content=content)

    document = parse_xmind(file)

    assert document.sheets[0].relationships == []
    assert any("关系" in warning for warning in document.warnings)


def test_explicit_xmindparser_backend_runs_dtd_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "entity.xmind"
    payload = '<!DOCTYPE content [<!ENTITY a "BOOM">]><content/>'
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", payload)
    called = False
    fake = types.ModuleType("xmindparser")
    fake.config = {}

    def parse(_path):
        nonlocal called
        called = True
        return []

    fake.xmind_to_dict = parse
    monkeypatch.setitem(sys.modules, "xmindparser", fake)
    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: True))

    with pytest.raises(ParseError, match="DTD"):
        parse_xmind(file, backend="xmindparser")

    assert not called


def test_xmindparser_malformed_labels_and_relationships_are_reported(
    legacy_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = types.ModuleType("xmindparser")
    fake.config = {}
    fake.xmind_to_dict = lambda _path: [
        {
            "id": "s",
            "title": "S",
            "topic": {"id": "r", "title": "根", "labels": 7},
            "relationships": "bad",
        }
    ]
    monkeypatch.setitem(sys.modules, "xmindparser", fake)
    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: True))

    document = XMindParserLibAdapter().parse(legacy_file)

    assert document.sheets[0].root.labels == []
    joined = " ".join(document.warnings)
    assert "labels" in joined
    assert "关系" in joined


def test_archive_entry_count_budget_is_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters import archive as archive_module

    file = write_zen_xmind(tmp_path / "count.xmind", [{"title": "S", "root": {"title": "根"}}])
    monkeypatch.setattr(archive_module, "MAX_ARCHIVE_ENTRIES", 1, raising=False)

    with pytest.raises(UnsupportedFormatError, match="条目"):
        parse_xmind(file)


def test_archive_total_uncompressed_budget_is_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters import archive as archive_module

    file = write_zen_xmind(tmp_path / "total.xmind", [{"title": "S", "root": {"title": "根"}}])
    monkeypatch.setattr(archive_module, "MAX_TOTAL_UNCOMPRESSED_BYTES", 1, raising=False)

    with pytest.raises(UnsupportedFormatError, match="解压后总大小"):
        parse_xmind(file)


def test_archive_file_size_budget_is_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters import archive as archive_module

    file = write_zen_xmind(tmp_path / "size.xmind", [{"title": "S", "root": {"title": "根"}}])
    monkeypatch.setattr(archive_module, "MAX_ARCHIVE_BYTES", 1, raising=False)

    with pytest.raises(UnsupportedFormatError, match="压缩包过大"):
        parse_xmind(file)


def test_oversized_content_json_is_not_hidden_by_xml_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters import archive as archive_module

    xml = (
        b'<xmap-content><sheet><title>S</title><topic id="r">'
        b"<title>root</title></topic></sheet></xmap-content>"
    )
    payload = json.dumps(
        [{"title": "S", "rootTopic": {"id": "r", "title": "root", "labels": ["x" * 80]}}]
    ).encode("utf-8")
    assert len(xml) < len(payload)
    file = tmp_path / "dual.xmind"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", xml)
        archive.writestr("content.json", payload)
    monkeypatch.setattr(archive_module, "MAX_ENTRY_BYTES", len(payload) - 1, raising=False)

    with pytest.raises(UnsupportedFormatError, match="content.json 过大"):
        parse_xmind(file)


def test_json_parse_fallback_still_rejects_xml_dtd(tmp_path: Path) -> None:
    file = tmp_path / "unsafe-fallback.xmind"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "content.xml",
            b'<!DOCTYPE xmap-content [<!ENTITY x "y">]>'
            b'<xmap-content><sheet><title>S</title><topic id="r">'
            b"<title>root</title></topic></sheet></xmap-content>",
        )
        archive.writestr("content.json", b"{broken")

    with pytest.raises(UnsafeContentError, match="DTD"):
        parse_xmind(file)


# ---------------------------------------------------------------------------
# Adapter edge branches: every malformed shape a real file can contain
# ---------------------------------------------------------------------------
def test_zen_adapter_ignores_an_xmind8_container(legacy_file: Path) -> None:
    adapter = XMindZenAdapter()

    assert adapter.detect_format(legacy_file) is None
    with pytest.raises(UnsupportedFormatError, match="content.json"):
        adapter.parse(legacy_file)


def test_zen_payload_may_wrap_the_sheet_list(tmp_path: Path) -> None:
    content = json.dumps(
        {"sheets": [{"id": "s", "title": "S", "rootTopic": {"id": "r", "title": "根"}}]}
    )
    file = write_zen_xmind(tmp_path / "wrapped.xmind", [], raw_content=content)

    document = parse_xmind(file)

    assert [sheet.title for sheet in document.sheets] == ["S"]


def test_zen_skips_malformed_sheets_and_keeps_the_good_one(tmp_path: Path) -> None:
    content = json.dumps(
        [
            42,
            {"id": "no-root", "title": "缺少根"},
            {"id": "ok", "title": "正常", "rootTopic": {"id": "r", "title": "根"}},
        ]
    )
    file = write_zen_xmind(tmp_path / "sheets.xmind", [], raw_content=content)

    document = parse_xmind(file)

    assert [sheet.title for sheet in document.sheets] == ["正常"]
    assert any("第 1 个 Sheet 结构异常" in warning for warning in document.warnings)
    assert any("第 2 个 Sheet 缺少根主题" in warning for warning in document.warnings)


def test_zen_without_any_usable_sheet_is_a_parse_error(tmp_path: Path) -> None:
    content = json.dumps([{"id": "no-root", "title": "缺少根"}])
    file = write_zen_xmind(tmp_path / "empty.xmind", [], raw_content=content)

    with pytest.raises(ParseError, match="没有可转换的 Sheet"):
        parse_xmind(file, backend="builtin")


def test_zen_non_object_child_is_counted_as_abnormal(tmp_path: Path) -> None:
    content = json.dumps(
        [
            {
                "id": "s",
                "title": "S",
                "rootTopic": {
                    "id": "r",
                    "title": "根",
                    "children": {"attached": [{"id": "c", "title": "子"}, 42]},
                },
            }
        ]
    )
    file = write_zen_xmind(tmp_path / "child.xmind", [], raw_content=content)

    document = parse_xmind(file)

    assert [child.title for child in document.sheets[0].root.children] == ["子"]
    assert any("异常结构" in warning for warning in document.warnings)


@pytest.mark.parametrize(
    ("notes", "expected"),
    [
        ("纯字符串备注", "纯字符串备注"),
        ({"plain": "明文备注"}, "明文备注"),
        ({"html": "<p>富文本<b>备注</b></p>"}, "富文本备注"),
        ({"plain": {"content": "  "}, "html": "<p>兜底</p>"}, "兜底"),
    ],
)
def test_zen_notes_shapes(tmp_path: Path, notes: object, expected: str) -> None:
    content = json.dumps(
        [{"id": "s", "title": "S", "rootTopic": {"id": "r", "title": "根", "notes": notes}}],
        ensure_ascii=False,
    )
    file = write_zen_xmind(tmp_path / "notes-shape.xmind", [], raw_content=content)

    assert parse_xmind(file).sheets[0].root.notes == expected


def test_zen_markers_accept_plain_strings(tmp_path: Path) -> None:
    content = json.dumps(
        [
            {
                "id": "s",
                "title": "S",
                "rootTopic": {
                    "id": "r",
                    "title": "根",
                    "markers": ["star-red", {"marker-id": "symbol-attention"}, 7, ""],
                },
            }
        ]
    )
    file = write_zen_xmind(tmp_path / "markers.xmind", [], raw_content=content)

    # Non-object markers are stringified; empty ones disappear.
    assert parse_xmind(file).sheets[0].root.markers == ["star-red", "symbol-attention", "7"]


def test_zen_hyperlink_object_is_read(tmp_path: Path) -> None:
    content = json.dumps(
        [
            {
                "id": "s",
                "title": "S",
                "rootTopic": {
                    "id": "r",
                    "title": "根",
                    "hyperlink": {"url": "https://example.com/doc"},
                },
            }
        ]
    )
    file = write_zen_xmind(tmp_path / "link.xmind", [], raw_content=content)

    assert parse_xmind(file).sheets[0].root.hyperlinks == ["https://example.com/doc"]


def test_adapter_validate_rejects_missing_file_directory_and_suffix(tmp_path: Path) -> None:
    adapter = XMindZenAdapter()

    with pytest.raises(InputNotFoundError):
        adapter.validate(tmp_path / "missing.xmind")
    with pytest.raises(InvalidInputError, match="不是文件"):
        adapter.validate(tmp_path)
    other = tmp_path / "note.md"
    other.write_text("x", encoding="utf-8")
    with pytest.raises(InvalidInputError, match="不是 .xmind"):
        adapter.validate(other)


def test_builtin_backend_never_touches_the_library(
    zen_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("backend=builtin 不应调用可选后端")

    monkeypatch.setattr(XMindParserLibAdapter, "parse", explode)

    document = parse_xmind(zen_file, backend="builtin")

    assert document.sheets[0].root.title == "项目规划"


def _dual_container_file(tmp_path: Path, json_payload: bytes, xml_payload: bytes) -> Path:
    file = tmp_path / "dual.xmind"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", json_payload)
        archive.writestr("content.xml", xml_payload)
    return file


def test_auto_reraises_when_no_optional_backend_can_help(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = _dual_container_file(
        tmp_path,
        b"{broken",
        b'<xmap-content><sheet><title>S</title><topic id="r"><title>root',
    )
    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: False))

    with pytest.raises(ParseError):
        parse_xmind(file)


def test_auto_hands_over_to_the_library_when_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters.base import RawDocument, RawSheet, RawTopic

    file = _dual_container_file(
        tmp_path,
        b"{broken",
        b'<xmap-content><sheet><title>S</title><topic id="r"><title>root',
    )
    calls: list[Path] = []

    def fake_parse(self, path: Path) -> RawDocument:
        calls.append(path)
        return RawDocument(
            source_path=str(path),
            source_format="xmindparser",
            sheets=[RawSheet(title="S", root=RawTopic(title="根"))],
        )

    monkeypatch.setattr(XMindParserLibAdapter, "available", staticmethod(lambda: True))
    monkeypatch.setattr(XMindParserLibAdapter, "parse", fake_parse)

    document = parse_xmind(file)

    assert calls == [file]
    assert document.sheets[0].root.title == "根"


def test_html_to_text_handles_empty_and_breaks() -> None:
    assert html_to_text(None) is None
    assert html_to_text("") is None
    assert html_to_text("<p>&nbsp;</p>") is None
    assert html_to_text("第一行<br>第二行<br/>第三行") == "第一行\n第二行\n第三行"
    assert html_to_text("a &amp; b &lt;c&gt;") == "a & b <c>"


# ---------------------------------------------------------------------------
# Archive inspection branches
# ---------------------------------------------------------------------------
def test_open_archive_rejects_a_directory(tmp_path: Path) -> None:
    from xmind2obsidian.adapters.archive import open_archive

    with pytest.raises(InvalidInputError, match="不是文件"):
        open_archive(tmp_path)


def test_impossible_compression_ratio_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters import archive as archive_module

    monkeypatch.setattr(archive_module, "MAX_COMPRESSION_RATIO", 2)
    file = tmp_path / "bomb.xmind"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", "[]")
        # Optional entries are validated while the container is being classified.
        archive.writestr("manifest.json", b" " * (2 * 1024 * 1024))

    with pytest.raises(UnsupportedFormatError, match="压缩比异常"):
        archive_module.inspect_archive(file)


def test_missing_entry_is_reported(tmp_path: Path) -> None:
    from xmind2obsidian.adapters.archive import open_archive, read_entry

    file = write_zen_xmind(tmp_path / "ok.xmind", [{"title": "S", "root": {"title": "根"}}])
    with open_archive(file) as archive, pytest.raises(UnsupportedFormatError, match="缺少"):
        read_entry(archive, "nope.json")


def test_optional_entry_handles_missing_and_unreadable_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.adapters.archive import _read_optional_entry, open_archive

    file = write_zen_xmind(tmp_path / "ok.xmind", [{"title": "S", "root": {"title": "根"}}])
    with open_archive(file) as archive:
        assert _read_optional_entry(archive, "nope.json") is None

        def broken(_self: object, _info: object) -> bytes:
            raise zipfile.BadZipFile("坏了")

        monkeypatch.setattr(zipfile.ZipFile, "read", broken)
        assert _read_optional_entry(archive, "manifest.json") is None


def test_json_bytes_helper_rejects_garbage() -> None:
    from xmind2obsidian.adapters.archive import _load_json_bytes

    assert _load_json_bytes(b"\xff\xfe") is None
    assert _load_json_bytes(b"{broken") is None
    assert _load_json_bytes(b"[1, 2]") is None
    assert _load_json_bytes(b'{"a": 1}') == {"a": 1}


def test_manifest_walk_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    from xmind2obsidian.adapters import archive as archive_module

    monkeypatch.setattr(archive_module, "_MAX_MANIFEST_NODES", 3)
    manifest = {"file-entries": {"a": {"b": {"c": {"d": {}}}}}}

    assert archive_module._json_declares_encryption(manifest) is False


def test_inspect_zip_rejects_a_renamed_archive(tmp_path: Path) -> None:
    from xmind2obsidian.adapters.archive import inspect_zip, open_archive

    file = write_zen_xmind(tmp_path / "renamed.xmind", [{"title": "S", "root": {"title": "根"}}])
    fake = tmp_path / "renamed.zip"
    fake.write_bytes(file.read_bytes())

    with open_archive(fake) as archive, pytest.raises(InvalidInputError, match="不是 .xmind"):
        inspect_zip(archive, fake)


def test_explicit_version_field_marks_a_2026_file(tmp_path: Path) -> None:
    from xmind2obsidian.adapters.archive import _version_string

    assert _version_string({"version": "2026.1.0"}) == "2026.1.0"
    assert _version_string({"creator": {"version": "26.0"}}) == "26.0"
    assert _version_string({"creator": {"appVersion": 7}}) is None
    assert _version_string({"creator": "XMind"}) is None
    assert _version_string({}) is None


# ---------------------------------------------------------------------------
# XMind 8 reader branches
# ---------------------------------------------------------------------------
def _legacy_container(tmp_path: Path, xml: str) -> Path:
    file = tmp_path / "legacy.xmind"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", xml)
    return file


def test_legacy_adapter_detects_only_xmind8(legacy_file: Path, zen_file: Path) -> None:
    from xmind2obsidian.adapters.xmind_legacy import XMindLegacyAdapter

    adapter = XMindLegacyAdapter()

    assert adapter.detect_format(legacy_file) == "xmind8"
    assert adapter.detect_format(zen_file) is None


def test_legacy_adapter_rejects_a_zen_only_container(zen_file: Path) -> None:
    from xmind2obsidian.adapters.xmind_legacy import XMindLegacyAdapter

    with pytest.raises(UnsupportedFormatError, match="content.xml"):
        XMindLegacyAdapter().parse(zen_file)


def test_legacy_xml_without_a_sheet_is_a_parse_error(tmp_path: Path) -> None:
    file = _legacy_container(
        tmp_path,
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"/>',
    )

    with pytest.raises(ParseError, match="没有 sheet 节点"):
        parse_xmind(file, backend="builtin")


def test_legacy_sheet_without_a_root_topic_is_skipped(tmp_path: Path) -> None:
    file = _legacy_container(
        tmp_path,
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0">'
        '<sheet id="s"><title>空</title></sheet>'
        "</xmap-content>",
    )

    with pytest.raises(ParseError, match="没有可转换的 Sheet"):
        parse_xmind(file, backend="builtin")


def test_legacy_detached_group_and_links_are_handled(tmp_path: Path) -> None:
    file = _legacy_container(
        tmp_path,
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"><sheet id="s">'
        "<title>S</title>"
        '<topic id="r" href="https://example.com/root"><title>根</title>'
        "<extensions>"
        '<extension provider="org.xmind.ui.hyperlink"><content>https://example.com/extra</content>'
        "</extension>"
        '<extension provider="org.xmind.ui.other"><content>忽略</content></extension>'
        "</extensions>"
        '<children><topics type="attached"><topic id="c"><title>子</title></topic></topics>'
        '<topics type="floating"><topic id="f"><title>浮动</title></topic></topics></children>'
        "</topic></sheet></xmap-content>",
    )

    document = parse_xmind(file)

    root = document.sheets[0].root
    assert root.hyperlinks == ["https://example.com/root", "https://example.com/extra"]
    assert [child.title for child in root.children] == ["子"]
    assert any("floating" in warning for warning in document.warnings)


def test_legacy_relationship_without_endpoints_is_reported(tmp_path: Path) -> None:
    file = _legacy_container(
        tmp_path,
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0"><sheet id="s">'
        '<title>S</title><topic id="r"><title>根</title></topic>'
        '<relationships><relationship id="rel-1" end1="r"/>'
        '<relationship id="rel-2" end1="r" end2="r"><title>自连</title></relationship>'
        "</relationships></sheet></xmap-content>",
    )

    document = parse_xmind(file)

    assert len(document.sheets[0].relationships) == 1
    assert any("缺少端点" in warning for warning in document.warnings)
