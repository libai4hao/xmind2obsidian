"""Smoke tests on the committed, desensitized real-export samples.

``tests/samples/*/content.json`` keeps the *container* of a 2021 XMind Zen
export — ``style`` / ``extensions`` / ``structureClass`` blocks, empty ``notes``
objects, markers, one summary, one boundary — with every title replaced by
``主题 N`` (``scripts/make_ci_samples.py`` regenerates it from the originals).
``conftest`` packs each folder into an ``.xmind`` archive, so these run in CI
where the real files are not available.
"""

from __future__ import annotations

import json
from pathlib import Path

from xmind2obsidian import ConvertOptions, convert_directory, convert_file
from xmind_fixtures import (
    load_document,
    mermaid_blocks,
    mermaid_map_rows,
    mermaid_node_ids,
    pack_json_sample,
)

SAMPLES = Path(__file__).parent / "samples"


def _packed(tmp_path: Path, name: str) -> Path:
    """Pack one committed sample on its own, for tests that need a single file."""
    return pack_json_sample(SAMPLES / name, tmp_path / f"{name}.xmind")


def _titles_and_count(path: Path) -> tuple[list[str], int]:
    content = json.loads(path.read_text(encoding="utf-8"))
    titles: list[str] = []
    stack = [sheet["rootTopic"] for sheet in content]
    while stack:
        topic = stack.pop()
        titles.append(topic.get("title") or "")
        stack.extend((topic.get("children") or {}).get("attached") or [])
    return titles, len(titles)


def test_committed_samples_hold_no_original_text() -> None:
    """Privacy guard: a sample may only carry placeholder titles."""
    for path in sorted(SAMPLES.rglob("content.json")):
        titles, _ = _titles_and_count(path)
        for title in titles:
            assert title.startswith(("主题 ", "分支问题 ")), (path.name, title)


def test_every_committed_sample_converts(packaged_samples_dir: Path, tmp_path: Path) -> None:
    batch = convert_directory(
        packaged_samples_dir, tmp_path / "out", ConvertOptions(recursive=True)
    )

    assert batch.total_files == len(list(SAMPLES.glob("*/content.json")))
    assert batch.failed_count == 0, [result.error for result in batch.failed_results()]

    for result in batch.results:
        _, expected = _titles_and_count(SAMPLES / Path(result.source).stem / "content.json")
        assert result.nodes == expected, result.source


def test_decision_topic_in_a_real_container_renders_as_a_diamond(tmp_path: Path) -> None:
    sample = _packed(tmp_path, "zen-33-with-decision")
    result = convert_file(sample, tmp_path / "out", ConvertOptions())
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")

    declared = [node_id for block in mermaid_blocks(text) for node_id in mermaid_node_ids(block)]
    assert len(declared) == result.nodes == 33
    assert '{"分支问题' in text


def test_summary_and_boundary_are_reported_not_dropped_silently(tmp_path: Path) -> None:
    sample = _packed(tmp_path, "zen-60-with-marks")
    result = convert_file(sample, tmp_path / "out", ConvertOptions())

    assert result.status == "success"
    joined = " ".join(result.warnings)
    assert "summary" in joined
    assert "boundary" in joined


def test_split_of_a_real_container_covers_every_topic(tmp_path: Path) -> None:
    sample = _packed(tmp_path, "zen-60-with-marks")
    options = ConvertOptions(max_nodes_per_graph=20)
    result = convert_file(sample, tmp_path / "out", options)
    text = (tmp_path / "out" / result.outputs[0]).read_text(encoding="utf-8")

    assert len(mermaid_blocks(text)) > 1
    rows = mermaid_map_rows(text)
    assert {xmind_id for _, xmind_id in rows} == {
        node.source_id or node.id
        for node in load_document(sample, options).sheets[0].nodes.values()
    }
