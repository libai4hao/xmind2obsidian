"""Adapter tests: container detection, both XMind flavours, failure modes."""

from __future__ import annotations

import json
import sys
import types
import zipfile
from pathlib import Path

import pytest

from xmind2obsidian.adapters import detect_format, parse_xmind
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
