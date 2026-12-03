"""CLI tests: commands, exit codes, report side effects."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from xmind2obsidian import __version__
from xmind2obsidian.cli import _count_decisions, main
from xmind2obsidian.core.rule_engine import RuleEngine


def test_version_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert f"xmind2obsidian {__version__}" in capsys.readouterr().out


def test_convert_command_writes_note_log_and_report(
    tmp_path: Path, legacy_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "vault"
    code = main(["convert", "-i", str(legacy_file), "-o", str(output)])

    captured = capsys.readouterr()
    assert code == 0
    assert "成功 1，失败 0" in captured.out
    assert (output / "项目规划.md").exists()
    assert (output / "logs" / "conversion.log").exists()
    assert (output / "conversion-report.json").exists()


def test_convert_command_flags_are_honoured(tmp_path: Path, legacy_file: Path) -> None:
    output = tmp_path / "vault"
    code = main(
        [
            "convert",
            "-i",
            str(legacy_file),
            "-o",
            str(output),
            "--mode",
            "flow",
            "--format",
            "both",
            "--no-report",
        ]
    )

    assert code == 0
    assert (output / "项目规划.md").exists()
    assert (output / "项目规划.mmd").exists()
    assert not (output / "conversion-report.json").exists()
    assert "mode: flow" in (output / "项目规划.md").read_text(encoding="utf-8")


def test_convert_command_returns_one_on_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "broken.xmind"
    broken.write_bytes(b"not a zip")

    code = main(["convert", "-i", str(broken), "-o", str(tmp_path / "out")])

    assert code == 1
    assert "失败 1" in capsys.readouterr().out


def test_info_command_text_and_json(legacy_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["info", str(legacy_file)]) == 0
    text = capsys.readouterr().out
    assert "项目流程" in text
    assert "节点 7" in text

    assert main(["info", str(legacy_file), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["format"] == "xmind8"
    assert payload["sheets"][0]["nodes"] == 7
    assert payload["sheets"][0]["decisions"] == 1


def test_count_decisions_marks_only_root_as_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_count_decisions must pass is_root=True only for the sheet root.

    is_root controls whether a non-decision node falls back to TOPIC (root) or
    STEP (children). Today decision classification ignores it, so the count is
    unaffected -- but passing True for every node is semantically wrong and
    becomes a real bug the moment classify's fallback logic is reused here.
    """
    child = SimpleNamespace(title="子节点？", markers=(), children=[])
    root = SimpleNamespace(title="根", markers=(), children=[child])

    seen: list[tuple[str, bool]] = []
    real_classify = RuleEngine.classify

    def spy(self: RuleEngine, title: str | None, **kwargs: object) -> object:
        seen.append((title or "", bool(kwargs.get("is_root", False))))
        return real_classify(self, title, **kwargs)

    monkeypatch.setattr(RuleEngine, "classify", spy)

    _count_decisions(root, RuleEngine())

    # Stack is LIFO: root is visited first, then the child. Only root may be True.
    assert seen == [("根", True), ("子节点？", False)]


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert "usage:" in capsys.readouterr().out


def test_missing_input_returns_two_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["convert", "-i", str(tmp_path / "missing.xmind"), "-o", str(tmp_path / "out")])

    captured = capsys.readouterr()
    assert code == 2
    assert "输入路径不存在" in captured.err
    assert "Traceback" not in captured.err


def test_non_xmind_input_returns_two(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")

    code = main(["convert", "-i", str(source), "-o", str(tmp_path / "out")])

    captured = capsys.readouterr()
    assert code == 2
    assert "不是 .xmind" in captured.err
    assert "Traceback" not in captured.err


def test_invalid_max_nodes_returns_two(
    tmp_path: Path, legacy_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "convert",
            "-i",
            str(legacy_file),
            "-o",
            str(tmp_path / "out"),
            "--max-nodes",
            "0",
        ]
    )

    captured = capsys.readouterr()
    assert code == 2
    assert "max_nodes_per_graph" in captured.err
    assert "Traceback" not in captured.err


def test_missing_config_returns_two(
    tmp_path: Path, legacy_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "convert",
            "-i",
            str(legacy_file),
            "-o",
            str(tmp_path / "out"),
            "--config",
            str(tmp_path / "missing.toml"),
        ]
    )

    captured = capsys.readouterr()
    assert code == 2
    assert "配置文件不存在" in captured.err
    assert "Traceback" not in captured.err


def test_info_on_corrupted_file_returns_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "broken.xmind"
    broken.write_bytes(b"not a zip")

    code = main(["info", str(broken)])

    captured = capsys.readouterr()
    assert code == 1
    assert "不是有效的 XMind" in captured.err
    assert "Traceback" not in captured.err


def test_info_on_directory_says_it_is_not_a_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A directory used to be reported as "不是 .xmind 文件", i.e. as a typo."""
    code = main(["info", str(tmp_path)])

    captured = capsys.readouterr()
    assert code == 2
    assert "输入不是文件" in captured.err
    assert "不是 .xmind" not in captured.err


def test_degraded_run_logs_and_reports_that_nothing_was_written(
    legacy_file: Path, tmp_path: Path
) -> None:
    """``--format mmd`` + every block degraded used to be a silent empty success."""
    output = tmp_path / "vault"

    code = main(
        [
            "convert",
            "-i",
            str(legacy_file),
            "-o",
            str(output),
            "--format",
            "mmd",
            "--max-nodes",
            "1",
            "--quiet",
        ]
    )

    assert code == 0
    assert not list(output.glob("*.mmd"))
    log = (output / "logs" / "conversion.log").read_text(encoding="utf-8")
    assert "降级为嵌套列表" in log
    assert "没有生成任何产物" in log
    report = json.loads((output / "conversion-report.json").read_text(encoding="utf-8"))
    warnings = report["results"][0]["warnings"]
    assert any("没有生成任何产物" in warning for warning in warnings)


def test_config_logging_section_is_honoured(tmp_path: Path, legacy_file: Path) -> None:
    log_dir = tmp_path / "config-logs"
    config = tmp_path / "config.toml"
    config.write_text(
        f'[logging]\nlevel = "DEBUG"\ndir = "{log_dir.as_posix()}"\n',
        encoding="utf-8",
    )

    code = main(
        [
            "convert",
            "-i",
            str(legacy_file),
            "-o",
            str(tmp_path / "out"),
            "--config",
            str(config),
        ]
    )

    assert code == 0
    assert (log_dir / "conversion.log").exists()


def test_invalid_log_level_returns_two(
    tmp_path: Path, legacy_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "convert",
            "-i",
            str(legacy_file),
            "-o",
            str(tmp_path / "out"),
            "--log-level",
            "NOT-A-LEVEL",
        ]
    )

    captured = capsys.readouterr()
    assert code == 2
    assert "未知日志级别" in captured.err
    assert "Traceback" not in captured.err


def test_os_error_outside_the_per_file_guard_exits_one(
    tmp_path: Path, legacy_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")

    code = main(
        [
            "convert",
            "-i",
            str(legacy_file),
            "-o",
            str(tmp_path / "vault"),
            "--log-dir",
            str(blocker / "logs"),
        ]
    )

    captured = capsys.readouterr()
    assert code == 1
    assert "错误：" in captured.err


def test_info_prints_parser_warnings(
    realistic_zen_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["info", str(realistic_zen_file)])

    captured = capsys.readouterr()
    assert code == 0
    assert "警告：已忽略 1 个 summary 项" in captured.out


def test_python_dash_m_entry_point_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    import runpy

    monkeypatch.setattr("sys.argv", ["xmind2obsidian", "--version"])

    with pytest.raises(SystemExit) as excinfo:
        runpy.run_module("xmind2obsidian", run_name="__main__")

    assert excinfo.value.code == 0


def test_info_recursion_error_is_friendly(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import xmind2obsidian.cli as cli

    source = tmp_path / "deep.xmind"
    source.write_bytes(b"placeholder")

    def raise_recursion(*args: object, **kwargs: object) -> object:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(cli, "parse_xmind", raise_recursion)
    code = main(["info", str(source)])

    captured = capsys.readouterr()
    assert code == 1
    assert "层级过深" in captured.err
    assert "Traceback" not in captured.err


def test_non_xmind_input_creates_no_output_tree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "note.txt"
    source.write_text("not an XMind file", encoding="utf-8")
    output = tmp_path / "vault"

    code = main(["convert", "-i", str(source), "-o", str(output)])

    captured = capsys.readouterr()
    assert code == 2
    assert "不是 .xmind" in captured.err
    assert not output.exists()


def test_chinese_output_survives_a_legacy_console_codepage() -> None:
    # Status lines are Chinese; a cp1252 console (an English Windows runner)
    # used to raise UnicodeEncodeError from a successful run.
    root = Path(__file__).resolve().parents[1]
    sample = root / "examples" / "input" / "发布流程.xmind"
    environment = {
        **os.environ,
        "PYTHONIOENCODING": "cp1252",
        "PYTHONPATH": str(root / "src"),
    }

    result = subprocess.run(
        [sys.executable, "-m", "xmind2obsidian", "info", str(sample)],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )

    assert result.returncode == 0, result.stderr
    assert "UnicodeEncodeError" not in result.stderr
    assert "Sheet" in result.stdout
