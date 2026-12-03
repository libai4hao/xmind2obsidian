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

import pytest

from xmind2obsidian import ConvertOptions, convert_file
from xmind2obsidian.adapters import xmind_zen
from xmind2obsidian.cli import build_parser
from xmind2obsidian.infrastructure.config import _ALLOWED_KEYS
from xmind2obsidian.infrastructure.logger import configure_logging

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


def test_deep_json_chain_parses_without_extra_frames(tmp_path: Path) -> None:
    """300 levels of ``children.attached`` parse, so our own walk adds no frames.

    Deliberately shallow: the real ceiling is the interpreter's JSON decoder
    (Python version *and* thread stack size decide it), so binding a test to a
    specific depth only produces environment-dependent failures.
    """
    source = _deep_json_chain(tmp_path / "deep.xmind", 300)

    result = convert_file(source, tmp_path / "out")

    assert result.status == "success", result.error
    assert result.nodes == 300


def test_json_decoder_recursion_error_is_reported_not_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Too-deep JSON must fail with the documented message, never a traceback."""
    source = _deep_json_chain(tmp_path / "deep.xmind", 8)

    class _Boom:
        JSONDecodeError = json.JSONDecodeError

        @staticmethod
        def loads(*_args, **_kwargs):
            raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(xmind_zen, "json", _Boom)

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


def _documented_defaults() -> dict[str, str]:
    """``flag -> default cell`` from the README parameter table."""
    block = README.split("### 参数")[1].split("退出码")[0]
    documented: dict[str, str] = {}
    for line in block.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        flags = re.findall(r"--[a-z][a-z-]*", cells[0]) if cells else []
        if len(cells) < 3 or not flags:
            continue
        flag = flags[-1].lstrip("-").replace("-", "_")
        documented[flag] = cells[2].strip("`")
    return documented


def test_readme_default_column_matches_the_code() -> None:
    """A default that drifts in code but not in the table is a silent lie.

    ``--config`` / ``--log-dir`` / ``--input`` / ``--output`` have prose instead
    of a literal default, so they are pinned explicitly.
    """
    options = ConvertOptions()
    parser = _convert_parser()
    cli_defaults = {action.dest: action.default for action in parser._actions}
    # ``--log-level`` stays unset on the parser so config/TOML can win; the
    # effective default lives in ``configure_logging``.
    assert cli_defaults["log_level"] is None
    expected: dict[str, str] = {
        "input": "必填",
        "output": "必填",
        "config": "无",
        "log_dir": "<output>/logs",
        "log_level": str(configure_logging.__kwdefaults__["level"]),
        "quiet": "false",
    }
    expected.update(
        {
            "recursive": options.recursive,
            "direction": options.direction,
            "mode": options.mode,
            "format": options.output_format,
            "split_sheets": options.split_sheets,
            "preserve_subdirs": options.preserve_subdirs,
            "overwrite": options.overwrite,
            "id_map": options.include_id_map,
            "timestamp": options.include_timestamp,
            "split_large_sheets": options.split_large_sheets,
            "max_nodes": options.max_nodes_per_graph,
            "max_edges": options.max_edges_per_graph,
            "max_chars": options.max_chars_per_graph,
            "backend": options.backend,
            "report": options.report,
        }
    )

    documented = _documented_defaults()
    assert set(documented) == set(expected), (
        f"参数表行与预期不一致：多 {sorted(set(documented) - set(expected))}，"
        f"缺 {sorted(set(expected) - set(documented))}"
    )
    mismatched = {
        flag: (documented[flag], str(value).lower() if isinstance(value, bool) else str(value))
        for flag, value in expected.items()
        if documented[flag] != (str(value).lower() if isinstance(value, bool) else str(value))
    }
    assert not mismatched, f"README 默认值与代码不一致：{mismatched}"


def test_readme_escaping_claim_matches_the_exporter() -> None:
    """The escaping paragraph must describe what ``_escape_inline`` really does."""
    from xmind2obsidian.exporters.markdown import _escape_inline, _hyperlink

    assert _escape_inline("*强调*") == "\\*强调\\*"
    assert _escape_inline("_斜体_") == "\\_斜体\\_"
    assert _escape_inline("~~删除~~") == "\\~\\~删除\\~\\~"
    assert _escape_inline("c_symbol_heart") == "c_symbol_heart"
    assert _hyperlink("https://example.com/a_b#frag") == "<https://example.com/a_b#frag>"

    paragraph = next(
        line for line in README.splitlines() if line.startswith("- **Obsidian 语法隔离**")
    )
    assert "目前不处理" not in paragraph
    for token in ("`*`", "`~`", "`_`", "`<https://…>`"):
        assert token in paragraph, f"README 转义段落缺少 {token}"
