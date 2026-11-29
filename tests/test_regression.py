"""End-to-end regression: golden output and byte-level reproducibility."""

from __future__ import annotations

from pathlib import Path

from xmind2obsidian.application import convert_file
from xmind2obsidian.core.options import ConvertOptions
from xmind_fixtures import write_zen_xmind

GOLDEN = Path(__file__).parent / "golden" / "legacy_sample.md"


def test_golden_output_is_stable(tmp_path: Path, legacy_file: Path) -> None:
    result = convert_file(legacy_file, tmp_path, ConvertOptions())

    assert result.success
    actual = (tmp_path / "项目规划.md").read_text(encoding="utf-8")
    expected = GOLDEN.read_text(encoding="utf-8")
    assert actual == expected


def test_two_runs_produce_identical_bytes(tmp_path: Path, zen_file: Path) -> None:
    first = convert_file(zen_file, tmp_path / "a", ConvertOptions())
    second = convert_file(zen_file, tmp_path / "b", ConvertOptions())

    assert first.success and second.success
    assert (tmp_path / "a" / "项目流程.md").read_bytes() == (
        tmp_path / "b" / "项目流程.md"
    ).read_bytes()


def test_all_formats_are_byte_stable(tmp_path: Path, zen_file: Path) -> None:
    for output_format, suffix in (
        ("md", ".md"),
        ("mmd", ".mmd"),
        ("json", ".json"),
        ("both", None),
    ):
        first = convert_file(
            zen_file, tmp_path / output_format / "a", ConvertOptions(output_format=output_format)
        )
        second = convert_file(
            zen_file, tmp_path / output_format / "b", ConvertOptions(output_format=output_format)
        )

        assert first.success and second.success
        suffixes = [".md", ".mmd"] if suffix is None else [suffix]
        for item in suffixes:
            left = tmp_path / output_format / "a" / f"项目流程{item}"
            right = tmp_path / output_format / "b" / f"项目流程{item}"
            assert left.read_bytes() == right.read_bytes()


def test_chinese_text_survives_the_round_trip(tmp_path: Path, legacy_file: Path) -> None:
    convert_file(legacy_file, tmp_path, ConvertOptions())
    text = (tmp_path / "项目规划.md").read_text(encoding="utf-8")

    assert "项目规划" in text
    assert "是否通过审核？" in text
    assert "进入下一阶段" in text
    assert "返回修改" in text
    assert "根节点备注" in text
    assert "| root-1 |" in text


def test_special_characters_survive_the_round_trip(tmp_path: Path) -> None:
    title = '部署：Windows (11) 数据库 | Redis API "接口" <配置文件>'
    file = write_zen_xmind(
        tmp_path / "特殊字符.xmind",
        [{"title": "特殊", "root": {"title": title, "children": [{"title": "结束"}]}}],
    )

    result = convert_file(file, tmp_path / "out", ConvertOptions())

    assert result.success
    text = (tmp_path / "out" / "特殊字符.md").read_text(encoding="utf-8")
    assert "Windows (11)" in text
    assert "#quot;" in text
    assert "#lt;配置文件#gt;" in text


def test_multi_sheet_document_keeps_both_sheets(multi_sheet_legacy: Path, tmp_path: Path) -> None:
    result = convert_file(multi_sheet_legacy, tmp_path, ConvertOptions())

    assert result.sheets == 2
    text = (tmp_path / "多Sheet.md").read_text(encoding="utf-8")
    assert "## 项目流程" in text
    assert "## 网络配置" in text
    assert text.count("```mermaid") == 2
