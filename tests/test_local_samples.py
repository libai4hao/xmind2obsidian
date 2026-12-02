"""Acceptance tests on real ``.xmind`` exports (opt-in, never in CI by default).

Point ``X2O_SAMPLE_DIR`` at a folder of files saved by the XMind app to run
them::

    $env:X2O_SAMPLE_DIR = "D:\\some\\folder"; python -m pytest tests/test_local_samples.py

The path stays in the environment because the repository must not depend on one
machine's layout, and the samples themselves stay out of the repository (they
are opaque binaries that nobody can review in a diff).
"""

from __future__ import annotations

import json
import zipfile
from collections import Counter
from pathlib import Path

import pytest

from xmind2obsidian import ConvertOptions, convert_directory
from xmind2obsidian.adapters import parse_xmind
from xmind_fixtures import (
    count_raw_topics,
    load_document,
    mermaid_blocks,
    mermaid_map_rows,
    mermaid_node_ids,
)


def _samples(directory: Path) -> list[Path]:
    return sorted(path for path in directory.rglob("*.xmind") if path.is_file())


def _container_topic_count(path: Path) -> int | None:
    """Independent oracle: count topics straight out of ``content.json``."""
    with zipfile.ZipFile(path) as archive:
        if "content.json" not in archive.namelist():
            return None
        sheets = json.loads(archive.read("content.json"))
    if isinstance(sheets, dict):
        sheets = sheets.get("sheets")
    if not isinstance(sheets, list):
        return None
    total = 0
    stack: list[object] = [sheet.get("rootTopic") for sheet in sheets if isinstance(sheet, dict)]
    while stack:
        topic = stack.pop()
        if not isinstance(topic, dict):
            continue
        total += 1
        attached = (topic.get("children") or {}).get("attached") or []
        stack.extend(attached)
    return total


def test_every_sample_converts(local_samples_dir: Path, tmp_path: Path) -> None:
    batch = convert_directory(local_samples_dir, tmp_path / "out", ConvertOptions(recursive=True))

    assert batch.total_files == len(_samples(local_samples_dir))
    assert batch.failed_count == 0, [result.error for result in batch.failed_results()]
    assert len(list((tmp_path / "out").rglob("*.md"))) == batch.total_files


def test_parser_agrees_with_the_container(local_samples_dir: Path) -> None:
    checked = 0
    for sample in _samples(local_samples_dir):
        expected = _container_topic_count(sample)
        if expected is None:
            continue
        assert count_raw_topics(parse_xmind(sample)) == expected, sample.name
        checked += 1
    assert checked, "样本目录里没有带 content.json 的文件"


def test_split_keeps_every_node(local_samples_dir: Path, tmp_path: Path) -> None:
    limit = 40
    options = ConvertOptions(recursive=True, max_nodes_per_graph=limit)
    batch = convert_directory(local_samples_dir, tmp_path / "out", options)
    assert batch.failed_count == 0

    checked = 0
    for result in batch.results:
        text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")
        blocks = mermaid_blocks(text)
        assert blocks, result.source

        per_block = [mermaid_node_ids(block) for block in blocks]
        for ids in per_block:
            assert 0 < len(ids) <= limit, (result.source, len(ids))
            assert len(ids) == len(set(ids)), result.source

        declared = [node_id for ids in per_block for node_id in ids]
        rows = mermaid_map_rows(text)
        # The table lists each node once per block it appears in; the table is
        # grouped by topic while the diagrams are grouped by block, so compare
        # as multisets rather than as ordered lists.
        assert Counter(mermaid_id for mermaid_id, _ in rows) == Counter(declared), result.source
        # Coverage is measured on XMind ids: every block repeats the ancestor
        # chain (178 topics over 7 blocks stay 178 distinct ids), so the set has
        # to match the parsed map exactly — nothing lost, nothing invented.
        expected: set[str] = set()
        for sheet in load_document(Path(result.source), options).sheets:
            expected |= {node.source_id or node.id for node in sheet.nodes.values()}
        assert {xmind_id for _, xmind_id in rows} == expected, result.source
        checked += 1
    assert checked, "样本目录里没有可转换的文件"


def test_second_run_changes_nothing(local_samples_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    options = ConvertOptions(recursive=True)
    convert_directory(local_samples_dir, out, options)
    before = {path.relative_to(out).as_posix(): path.read_bytes() for path in out.rglob("*.md")}

    convert_directory(local_samples_dir, out, options)
    after = {path.relative_to(out).as_posix(): path.read_bytes() for path in out.rglob("*.md")}

    assert before == after


def test_optional_backend_parity(local_samples_dir: Path) -> None:
    pytest.importorskip("xmindparser", reason="需要安装可选后端 xmindparser")

    checked = 0
    for sample in _samples(local_samples_dir):
        expected = _container_topic_count(sample)
        if expected is None:
            continue
        library = count_raw_topics(parse_xmind(sample, backend="xmindparser"))
        assert library == expected, sample.name
        checked += 1
    assert checked
