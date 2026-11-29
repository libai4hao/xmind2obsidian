"""Batch conversion tests: isolation, sub-directories, collisions, formats."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from xmind2obsidian.application import convert_file, convert_path
from xmind2obsidian.core.options import ConvertOptions
from xmind2obsidian.infrastructure.report import write_json_report
from xmind_fixtures import write_zen_xmind


def test_batch_isolates_a_corrupted_file(tmp_path: Path, legacy_file: Path, zen_file: Path) -> None:
    source = tmp_path / "src"
    source.mkdir()
    shutil.copy2(legacy_file, source / legacy_file.name)
    shutil.copy2(zen_file, source / zen_file.name)
    (source / "损坏.xmind").write_bytes(b"not a zip")

    batch = convert_path(source, tmp_path / "out")

    assert batch.total_files == 3
    assert batch.success_count == 2
    assert batch.failed_count == 1
    failed = batch.failed_results()[0]
    assert "损坏.xmind" in failed.source
    assert failed.error
    assert (tmp_path / "out" / "项目规划.md").exists()
    assert (tmp_path / "out" / "项目流程.md").exists()


def test_subdirectories_are_preserved_and_recursive_is_opt_in(
    tmp_path: Path, zen_file: Path
) -> None:
    root = tmp_path / "src"
    nested = root / "网络配置"
    nested.mkdir(parents=True)
    shutil.copy2(zen_file, nested / "Clash.xmind")

    flat = convert_path(root, tmp_path / "flat")
    assert flat.total_files == 0
    assert (tmp_path / "flat" / "logs").exists() is False

    batch = convert_path(root, tmp_path / "deep", ConvertOptions(recursive=True))
    assert batch.total_files == 1
    assert batch.outputs == ["网络配置/Clash.md"]


def test_existing_output_is_never_overwritten(tmp_path: Path, legacy_file: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "项目规划.md").write_text("KEEP", encoding="utf-8")

    result = convert_file(legacy_file, out)

    assert result.success
    assert "项目规划 (2).md" in result.outputs
    assert (out / "项目规划.md").read_text(encoding="utf-8") == "KEEP"


def test_overwrite_option_replaces_existing_output(tmp_path: Path, legacy_file: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "项目规划.md").write_text("OLD", encoding="utf-8")

    result = convert_file(legacy_file, out, ConvertOptions(overwrite=True))

    assert result.outputs == ["项目规划.md"]
    assert "KEEP" not in (out / "项目规划.md").read_text(encoding="utf-8")


def test_split_sheets_generates_one_file_per_sheet(
    tmp_path: Path, multi_sheet_legacy: Path
) -> None:
    result = convert_file(multi_sheet_legacy, tmp_path / "out", ConvertOptions(split_sheets=True))

    assert result.sheets == 2
    assert sorted(result.outputs) == ["多Sheet - 网络配置.md", "多Sheet - 项目流程.md"]


def test_format_mmd_and_both(tmp_path: Path, legacy_file: Path) -> None:
    mmd = convert_file(legacy_file, tmp_path / "mmd", ConvertOptions(output_format="mmd"))
    assert mmd.outputs == ["项目规划.mmd"]
    assert "flowchart TD" in (tmp_path / "mmd" / "项目规划.mmd").read_text(encoding="utf-8")

    both = convert_file(legacy_file, tmp_path / "both", ConvertOptions(output_format="both"))
    assert sorted(both.outputs) == ["项目规划.md", "项目规划.mmd"]


def test_format_json_contains_ir(tmp_path: Path, legacy_file: Path) -> None:
    result = convert_file(legacy_file, tmp_path / "json", ConvertOptions(output_format="json"))
    assert result.outputs == ["项目规划.json"]

    payload = json.loads((tmp_path / "json" / "项目规划.json").read_text(encoding="utf-8"))
    assert payload["source"] == "项目规划.xmind"
    assert payload["sheets"][0]["nodes"][0]["title"] == "项目规划"
    assert payload["sheets"][0]["relationships"][0]["title"] == "前置"


def test_large_sheet_is_split_by_top_level_branch(tmp_path: Path) -> None:
    root = {
        "title": "大图",
        "children": [
            {"title": f"分支{i}", "children": [{"title": f"节点{i}-{j}"} for j in range(6)]}
            for i in range(3)
        ],
    }
    file = write_zen_xmind(tmp_path / "big.xmind", [{"title": "S", "root": root}])

    result = convert_file(
        file, tmp_path / "out", ConvertOptions(max_nodes_per_graph=8, split_large_sheets=True)
    )

    text = (tmp_path / "out" / "big.md").read_text(encoding="utf-8")
    assert result.success
    assert text.count("### 分支：") == 3
    assert "- 图表分块：3（按顶层分支拆分）" in text


def test_report_json_structure(tmp_path: Path, legacy_file: Path) -> None:
    batch = convert_path(legacy_file, tmp_path / "out")
    report = write_json_report(batch, tmp_path / "out" / "conversion-report.json")
    payload = json.loads(report.read_text(encoding="utf-8"))

    assert payload["total_files"] == 1
    assert payload["success"] == 1
    assert payload["failed"] == 0
    assert payload["results"][0]["nodes"] == 7
    assert payload["results"][0]["sheets"] == 1
    assert payload["results"][0]["outputs"] == ["项目规划.md"]


def test_empty_directory_reports_no_files(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    batch = convert_path(empty, tmp_path / "out")

    assert batch.total_files == 0
    assert batch.results == []
    assert batch.warnings


def test_preserve_subdirs_can_be_disabled(tmp_path: Path, zen_file: Path) -> None:
    root = tmp_path / "src"
    nested = root / "a" / "b"
    nested.mkdir(parents=True)
    shutil.copy2(zen_file, nested / "deep.xmind")

    batch = convert_path(
        root,
        tmp_path / "out",
        ConvertOptions(recursive=True, preserve_subdirs=False),
    )

    assert batch.outputs == ["deep.md"]
