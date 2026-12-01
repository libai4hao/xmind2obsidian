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
import re
import zipfile
from pathlib import Path

import pytest

from xmind2obsidian import ConvertOptions, convert_directory
from xmind2obsidian.adapters import parse_xmind
from xmind_fixtures import count_raw_topics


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


def _node_ids(text: str) -> list[str]:
    blocks = re.findall(r"```mermaid\n(.*?)```", text, re.S)
    return [node_id for block in blocks for node_id in re.findall(r"^ {4}(N\d+)\[", block, re.M)]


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
    options = ConvertOptions(recursive=True, max_nodes_per_graph=40)
    batch = convert_directory(local_samples_dir, tmp_path / "out", options)
    assert batch.failed_count == 0

    for result in batch.results:
        text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")
        files = _node_ids(text)
        blocks = len(re.findall(r"```mermaid", text))
        assert len(files) == len(set(files)), result.source
        assert len(files) == result.nodes + blocks - 1, result.source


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
