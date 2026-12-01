"""Batch conversion tests: isolation, sub-directories, collisions, formats."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from xmind2obsidian.application import convert_file, convert_path
from xmind2obsidian.core.options import ConvertOptions
from xmind2obsidian.infrastructure.discovery import discover_xmind_files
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
    assert "- 图表分块：3（按分支递归拆分）" in text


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


def test_split_graph_warns_about_cross_branch_relationship(tmp_path: Path) -> None:
    root = {
        "id": "r",
        "title": "根",
        "children": [
            {
                "id": "a",
                "title": "分支A",
                "children": [{"id": f"a{i}", "title": f"A{i}"} for i in range(6)],
            },
            {
                "id": "b",
                "title": "分支B",
                "children": [{"id": f"b{i}", "title": f"B{i}"} for i in range(6)],
            },
        ],
    }
    file = write_zen_xmind(
        tmp_path / "split-relation.xmind",
        [
            {
                "title": "S",
                "root": root,
                "relationships": [{"source": "a", "target": "b", "title": "跨分支"}],
            }
        ],
    )

    result = convert_file(
        file,
        tmp_path / "out",
        ConvertOptions(max_nodes_per_graph=8, split_large_sheets=True),
    )

    assert result.success
    assert any("跨图表分块" in warning for warning in result.warnings)
    text = (tmp_path / "out" / "split-relation.md").read_text(encoding="utf-8")
    assert "跨图表分块" in text
    assert "| 分块 | Mermaid ID |" in text
    assert text.count("| r |") == 2
    assert "N0009" in text


def test_single_chain_over_threshold_degrades_to_list(tmp_path: Path) -> None:
    """A map with no branch to split at must not keep an unrenderable diagram."""
    node: dict = {"title": "N29"}
    for index in range(28, -1, -1):
        node = {"title": f"N{index}", "children": [node]}
    root = {"title": "根", "children": [node]}
    file = write_zen_xmind(tmp_path / "single.xmind", [{"title": "S", "root": root}])

    result = convert_file(
        file,
        tmp_path / "out",
        ConvertOptions(max_nodes_per_graph=8, split_large_sheets=True),
    )

    assert result.success
    assert any("降级为嵌套列表" in warning for warning in result.warnings)
    text = (tmp_path / "out" / "single.md").read_text(encoding="utf-8")
    assert "降级为嵌套列表" in text
    # no Mermaid block at all: Obsidian would refuse to render it anyway
    assert "```mermaid" not in text
    # and the content is still there
    for index in range(30):
        assert f"N{index}" in text


def test_multi_format_failure_does_not_leave_unreported_output(
    tmp_path: Path, legacy_file: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "项目规划.mmd").mkdir()

    result = convert_file(legacy_file, out, ConvertOptions(output_format="both", overwrite=True))

    assert not result.success
    assert result.outputs == []
    assert not (out / "项目规划.md").exists()
    assert (out / "项目规划.mmd").is_dir()


def test_discovery_accepts_uppercase_suffix(tmp_path: Path, legacy_file: Path) -> None:
    source_dir = tmp_path / "upper-case"
    source_dir.mkdir()
    source = source_dir / "UPPER.XMIND"
    shutil.copy2(legacy_file, source)

    assert discover_xmind_files(source_dir) == [source]


# ---------------------------------------------------------------------------
# Application-layer failure paths
# ---------------------------------------------------------------------------
def test_allocator_gives_up_when_every_candidate_is_taken() -> None:
    import pytest

    from xmind2obsidian.application import OutputAllocator
    from xmind2obsidian.core.errors import OutputWriteError

    allocator = OutputAllocator()
    allocator._free = lambda *_args, **_kwargs: False  # type: ignore[method-assign]

    with pytest.raises(OutputWriteError, match="找到可用的输出文件名"):
        allocator.allocate(Path("note.md"), overwrite=False)


def test_reuse_identical_ignores_an_undecodable_file(tmp_path: Path) -> None:
    from xmind2obsidian.application import OutputAllocator

    target = tmp_path / "note.md"
    target.write_bytes(b"\xff\xfe not utf-8")

    assert OutputAllocator().reuse_identical(target, "content") is False


def test_recursion_error_is_reported_per_file(tmp_path: Path, monkeypatch) -> None:

    from xmind2obsidian import application

    def explode(*_args, **_kwargs):
        raise RecursionError("太深了")

    monkeypatch.setattr(application, "parse_xmind", explode)
    file = write_zen_xmind(tmp_path / "deep.xmind", [{"title": "S", "root": {"title": "根"}}])

    result = application.convert_file(file, tmp_path / "out", ConvertOptions())

    assert result.status == "failed"
    assert "层级过深" in result.error
    assert result.outputs == []


def test_unexpected_error_is_logged_with_a_traceback(tmp_path: Path, monkeypatch) -> None:
    from xmind2obsidian import application

    def explode(*_args, **_kwargs):
        raise RuntimeError("意外")

    monkeypatch.setattr(application, "parse_xmind", explode)
    file = write_zen_xmind(tmp_path / "boom.xmind", [{"title": "S", "root": {"title": "根"}}])

    result = application.convert_file(file, tmp_path / "out", ConvertOptions())

    assert result.status == "failed"
    assert result.error.startswith("RuntimeError: 意外")


def test_directory_conversion_can_force_recursion(tmp_path: Path, zen_file: Path) -> None:
    import shutil

    from xmind2obsidian.application import convert_directory

    nested = tmp_path / "src" / "子目录"
    nested.mkdir(parents=True)
    shutil.copy2(zen_file, nested / zen_file.name)

    flat = convert_directory(tmp_path / "src", tmp_path / "flat", ConvertOptions())
    deep = convert_directory(tmp_path / "src", tmp_path / "deep", ConvertOptions(), recursive=True)

    assert flat.total_files == 0
    assert deep.total_files == 1


def test_source_outside_the_input_root_falls_back_to_the_output_root(
    tmp_path: Path, zen_file: Path, monkeypatch
) -> None:
    from xmind2obsidian import application

    def handler(_base: Path, recursive: bool = False) -> list[Path]:  # noqa: ARG001
        return [zen_file]

    monkeypatch.setattr(application, "discover_xmind_files", handler)

    batch = application.convert_directory(
        tmp_path / "missing-base", tmp_path / "out", ConvertOptions(preserve_subdirs=True)
    )

    assert batch.success_count == 1
    assert batch.results[0].outputs == ["项目流程.md"]


def test_output_outside_the_report_root_is_reported_by_name(tmp_path: Path, zen_file: Path) -> None:
    from xmind2obsidian.application import convert_file as app_convert_file

    result = app_convert_file(
        zen_file, tmp_path / "out", ConvertOptions(), report_root=tmp_path / "elsewhere"
    )

    assert result.success
    assert result.outputs == ["项目流程.md"]


def test_multi_sheet_mmd_names_include_the_sheet(multi_sheet_legacy: Path, tmp_path: Path) -> None:
    from xmind2obsidian.application import convert_file as app_convert_file

    result = app_convert_file(
        multi_sheet_legacy, tmp_path / "out", ConvertOptions(output_format="mmd")
    )

    assert sorted(result.outputs) == ["多Sheet - 网络配置.mmd", "多Sheet - 项目流程.mmd"]
