"""Regression tests for the findings of the fourth code review (2026-12-02).

Three of the four findings were data-loss / compatibility bugs; the fourth was a
quadratic split planner. Each case below reproduces the reviewer's scenario
first and then pins the fixed behaviour.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from xmind2obsidian import ConvertOptions, convert_file
from xmind2obsidian.cli import main
from xmind2obsidian.core.graph_builder import GraphBuilder, build_sheet_graphs
from xmind2obsidian.core.models import Sheet, TopicNode
from xmind2obsidian.infrastructure.file_writer import sanitize_filename
from xmind_fixtures import write_zen_xmind


def _single_node_xmind(path: Path) -> Path:
    return write_zen_xmind(path, [{"id": "s", "title": "S", "root": {"id": "r", "title": "根"}}])


def _chain_sheet(length: int, *, branch_children: int = 0, grandchildren: int = 0) -> Sheet:
    """A single-deep chain, optionally branching at the very bottom."""
    nodes: dict[str, TopicNode] = {}
    for index in range(length):
        nodes[f"n{index}"] = TopicNode(
            id=f"n{index}",
            title=f"节点 {index}",
            parent_id=None if index == 0 else f"n{index - 1}",
            depth=index,
        )
    for index in range(length - 1):
        nodes[f"n{index}"].children = [f"n{index + 1}"]
    for offset in range(branch_children):
        child_id = f"b{offset}"
        nodes[child_id] = TopicNode(
            id=child_id,
            title=f"分支 {offset}",
            parent_id=f"n{length - 1}",
            depth=length,
        )
        nodes[f"n{length - 1}"].children.append(child_id)
        for leaf in range(grandchildren):
            leaf_id = f"b{offset}-{leaf}"
            nodes[leaf_id] = TopicNode(
                id=leaf_id,
                title=f"叶子 {offset}-{leaf}",
                parent_id=child_id,
                depth=length + 1,
            )
            nodes[child_id].children.append(leaf_id)
    return Sheet(id="s1", title="链", root_id="n0", nodes=nodes)


# ------------------------------------------------------- numbered output files
def test_overwrite_never_reaches_a_numbered_sibling(tmp_path: Path) -> None:
    """``--overwrite`` must not overwrite ``conversion-report (2).json``.

    The report name is reserved for the run report, so the JSON IR of a source
    called ``conversion-report.xmind`` lands on a numbered sibling. That sibling
    used to be treated as this run's own output whenever ``--overwrite`` was set.
    """
    source = _single_node_xmind(tmp_path / "conversion-report.xmind")
    out = tmp_path / "out"
    out.mkdir()
    victim = out / "conversion-report (2).json"
    victim.write_text("KEEP ME", encoding="utf-8")

    code = main(
        [
            "convert",
            "-i",
            str(source),
            "-o",
            str(out),
            "--format",
            "json",
            "--report",
            "--overwrite",
        ]
    )

    assert code == 0
    assert victim.read_text(encoding="utf-8") == "KEEP ME"
    assert (out / "conversion-report (3).json").is_file()
    assert json.loads((out / "conversion-report (3).json").read_text(encoding="utf-8"))["sheets"]


def test_overwrite_still_rewrites_the_unnumbered_target(tmp_path: Path) -> None:
    """The stricter allocator must not turn ``--overwrite`` into a no-op."""
    source = _single_node_xmind(tmp_path / "note.xmind")
    out = tmp_path / "out"
    convert_file(source, out, ConvertOptions(overwrite=True))
    target = out / "note.md"
    target.write_text("旧内容", encoding="utf-8")

    result = convert_file(source, out, ConvertOptions(overwrite=True))

    assert result.status == "success"
    assert result.outputs == ["note.md"]
    assert "旧内容" not in target.read_text(encoding="utf-8")
    assert sorted(path.name for path in out.iterdir()) == ["note.md"]


# ------------------------------------------------------ Windows reserved names
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("CON", "_CON"),
        ("con", "_con"),
        ("CON.txt", "_CON.txt"),
        ("NUL.tar.gz", "_NUL.tar.gz"),
        ("aux.md", "_aux.md"),
        ("CON .md", "_CON .md"),
        ("COM\u00b9", "_COM\u00b9"),
        ("LPT\u00b3.txt", "_LPT\u00b3.txt"),
        ("CONSOLE", "CONSOLE"),
        ("我的 CON 图", "我的 CON 图"),
    ],
)
def test_reserved_device_names_are_detected_before_the_first_dot(raw: str, expected: str) -> None:
    assert sanitize_filename(raw) == expected


def test_reserved_device_stem_still_converts(tmp_path: Path) -> None:
    """A real conversion, not just the sanitiser: the .md file must be writable."""
    source = write_zen_xmind(
        tmp_path / "CON.xmind",
        [{"id": "s", "title": "NUL.txt", "root": {"id": "r", "title": "根"}}],
    )
    out = tmp_path / "out"

    result = convert_file(source, out, ConvertOptions(split_sheets=False))

    assert result.status == "success"
    assert (out / "_CON.md").is_file()


# ---------------------------------------------------------- split planner cost
def test_deep_chain_is_planned_without_rebuilding_every_level(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 2000-node chain must not call ``build`` once per level.

    Every call builds the whole ancestor path, so one call per level is what made
    split planning quadratic (18s for 5000 nodes before the fix).
    """
    calls: list[str] = []
    original = GraphBuilder.build

    def counting_build(self, sheet, **kwargs):  # noqa: ANN001, ANN003
        calls.append(kwargs.get("branch_root") or "<全图>")
        return original(self, sheet, **kwargs)

    monkeypatch.setattr(GraphBuilder, "build", counting_build)

    blocks = build_sheet_graphs(_chain_sheet(2000), ConvertOptions())

    assert len(calls) <= 2, f"构建次数应接近 1，实际 {len(calls)}"
    assert len(blocks) == 1
    assert blocks[0].fallback
    assert blocks[0].node_count == 2000


def test_chain_branching_at_the_bottom_still_splits() -> None:
    """The cheaper planner must keep the old split decisions on branching maps.

    Every block carries the 40-node ancestor path, so a 45-node budget lets each
    of the six bottom branches become its own diagram.
    """
    sheet = _chain_sheet(40, branch_children=6, grandchildren=2)
    options = ConvertOptions(max_nodes_per_graph=45)

    blocks = build_sheet_graphs(sheet, options)

    assert len(blocks) == 6
    assert all(block.node_count <= 45 for block in blocks)
    assert all(not block.fallback for block in blocks)
