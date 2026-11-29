"""Adapter tests: container detection, both XMind flavours, failure modes."""

from __future__ import annotations

import json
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
    assert document.sheets[0].root.title == PROJECT_ROOT["title"]
