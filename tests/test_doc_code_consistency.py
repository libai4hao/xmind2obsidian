"""Keep the docs honest: parameter table, config keys and the depth contract.

These are cheap structural checks. They do not prove prose is *right*, but they
fail loudly the moment a new CLI switch or config key lands without its row,
which is the drift that actually happens.
"""

from __future__ import annotations

import json
import re
import tomllib
import zipfile
from pathlib import Path

from xmind2obsidian import ConvertOptions, convert_file
from xmind2obsidian.cli import build_parser
from xmind2obsidian.infrastructure.config import _ALLOWED_KEYS

REPO_ROOT = Path(__file__).resolve().parents[1]
README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")


def _convert_parser():
    parser = build_parser()
    return parser._subparsers._group_actions[0].choices["convert"]  # noqa: SLF001


def test_readme_parameter_table_lists_every_flag() -> None:
    """Every ``--flag`` of ``convert`` needs a row; the table is what users read."""
    block = README.split("### 参数")[1].split("退出码")[0]
    documented = set(re.findall(r"--[a-z][a-z-]*", block))
    flags = {
        option
        for action in _convert_parser()._actions
        for option in action.option_strings
        if option.startswith("--") and not option.startswith("--no-") and option != "--help"
    }
    missing = sorted(flags - documented)
    assert not missing, f"README 参数表缺少：{missing}"


def test_readme_config_sample_matches_the_schema() -> None:
    """The TOML sample must be loadable and cover every accepted key."""
    block = README.split("```toml")[1].split("```")[0]
    sample = tomllib.loads(block)
    for section, keys in _ALLOWED_KEYS.items():
        documented = set(sample.get(section) or {})
        assert documented == set(keys), (
            f"{section} 段与 _ALLOWED_KEYS 不一致：缺 {sorted(set(keys) - documented)}，"
            f"多 {sorted(documented - set(keys))}"
        )


def _deep_json_chain(path: Path, depth: int) -> Path:
    topic = f'{{"title": "node{depth}"}}'
    for index in range(depth - 1, 0, -1):
        topic = f'{{"title": "node{index}", "children": {{"attached": [{topic}]}}}}'
    content = f'[{{"id": "sheet-1", "class": "sheet", "title": "链", "rootTopic": {topic}}}]'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", content)
        archive.writestr(
            "metadata.json", json.dumps({"creator": {"name": "XMind", "version": "12.0.0"}})
        )
        archive.writestr("manifest.json", json.dumps({"file-entries": {}}))
    return path


def test_deep_json_chain_is_walked_without_our_own_recursion(tmp_path: Path) -> None:
    """A 600-level ``content.json`` parses: our own walk adds no frames per level.

    The ceiling itself is CPython's C recursion cap (~1000 levels for this shape
    on 3.12+), not our traversal; see the friendly-failure case below.
    """
    source = _deep_json_chain(tmp_path / "deep.xmind", 600)

    result = convert_file(source, tmp_path / "out")

    assert result.status == "success", result.error
    assert result.nodes == 600


def test_json_decoder_recursion_error_is_reported_not_raised(tmp_path: Path) -> None:
    """Too-deep JSON must fail with the documented message, never a traceback."""
    source = _deep_json_chain(tmp_path / "deep.xmind", 1600)

    result = convert_file(source, tmp_path / "out")

    assert result.status == "failed"
    assert "层级过深" in (result.error or "")
    assert "content.json" in (result.error or "")
    assert result.outputs == []
    assert not list((tmp_path / "out").glob("*.md"))


def test_documented_budgets_are_the_real_defaults() -> None:
    """The three Mermaid budgets quoted in the table are the dataclass defaults."""
    options = ConvertOptions()
    assert (options.max_nodes_per_graph, options.max_edges_per_graph) == (300, 500)
    assert options.max_chars_per_graph == 50000
    assert options.report is True
    assert options.split_large_sheets is True
