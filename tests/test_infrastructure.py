"""Infrastructure tests: discovery, safe names and atomic writes."""

from __future__ import annotations

from pathlib import Path

import pytest

from xmind2obsidian.core.errors import InputNotFoundError, InvalidInputError, OutputWriteError
from xmind2obsidian.infrastructure.discovery import discover_xmind_files
from xmind2obsidian.infrastructure.file_writer import (
    atomic_write_text,
    sanitize_filename,
    unique_path,
)


def test_discovery_rejects_missing_path(tmp_path: Path) -> None:
    with pytest.raises(InputNotFoundError):
        discover_xmind_files(tmp_path / "missing")


def test_discovery_rejects_non_xmind_file(tmp_path: Path) -> None:
    file = tmp_path / "notes.txt"
    file.write_text("x", encoding="utf-8")
    with pytest.raises(InvalidInputError):
        discover_xmind_files(file)


def test_discovery_recursive_and_empty(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "a.xmind").write_text("x", encoding="utf-8")

    assert discover_xmind_files(tmp_path, recursive=False) == []
    assert discover_xmind_files(tmp_path, recursive=True) == [nested / "a.xmind"]


def test_sanitize_filename_edge_cases() -> None:
    assert sanitize_filename("  ..  ") == "未命名"
    assert sanitize_filename("CON") == "_CON"
    assert len(sanitize_filename("字" * 200)) <= 90
    assert sanitize_filename('a<b>c:"d"') == "a b c d"


def test_sanitize_filename_respects_portable_component_budgets() -> None:
    for value in ("字" * 200, "😀" * 200):
        name = sanitize_filename(value)
        assert len(name.encode("utf-8")) <= 110
        assert len(name.encode("utf-16-le")) // 2 <= 110


def test_unique_path_finds_next_number(tmp_path: Path) -> None:
    original = tmp_path / "note.md"
    original.write_text("x", encoding="utf-8")
    second = unique_path(original)
    second.write_text("x", encoding="utf-8")

    assert second.name == "note (2).md"
    assert unique_path(original).name == "note (3).md"


def test_unique_path_exhaustion(tmp_path: Path) -> None:
    original = tmp_path / "note.md"
    original.write_text("x", encoding="utf-8")

    with pytest.raises(OutputWriteError):
        unique_path(original, start=2, limit=1)


def test_atomic_write_preserves_existing_and_creates_parents(tmp_path: Path) -> None:
    target = tmp_path / "deep" / "note.md"
    written = atomic_write_text(target, "first\n")
    assert written.read_text(encoding="utf-8") == "first\n"

    second = atomic_write_text(target, "second\n", overwrite=False)
    assert second.name == "note (2).md"
    assert target.read_text(encoding="utf-8") == "first\n"

    atomic_write_text(target, "replaced\n", overwrite=True)
    assert target.read_text(encoding="utf-8") == "replaced\n"


def test_atomic_write_reports_directory_creation_failure(tmp_path: Path) -> None:
    blocker = tmp_path / "blocked"
    blocker.write_text("x", encoding="utf-8")

    with pytest.raises(OutputWriteError, match="无法创建输出目录"):
        atomic_write_text(blocker / "note.md", "x")


def test_logging_uses_bounded_rotation(tmp_path: Path) -> None:
    from logging.handlers import RotatingFileHandler

    from xmind2obsidian.core.errors import InvalidInputError
    from xmind2obsidian.infrastructure.logger import configure_logging, get_logger

    log_file = tmp_path / "conversion.log"
    logger = configure_logging(log_file=log_file, level="DEBUG", quiet=True)
    handlers = [handler for handler in logger.handlers if isinstance(handler, RotatingFileHandler)]

    assert len(handlers) == 1
    assert handlers[0].maxBytes == 5 * 1024 * 1024
    assert handlers[0].backupCount == 3
    assert get_logger().name == "xmind2obsidian"

    with pytest.raises(InvalidInputError):
        configure_logging(level="LOUD", quiet=True)


@pytest.mark.parametrize(
    "error",
    [
        OSError("simulated write failure"),
        UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed"),
    ],
)
def test_stage_failure_removes_the_reserved_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    from xmind2obsidian.infrastructure import file_writer

    original = Path.write_text

    def failing_write(path: Path, *args, **kwargs):
        if path.name.endswith(".tmp"):
            raise error
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failing_write)
    target = tmp_path / "reserved.md"

    with pytest.raises(OutputWriteError):
        file_writer.atomic_write_text(target, "content")

    assert not target.exists()


def test_log_output_escapes_control_characters(tmp_path: Path) -> None:
    from xmind2obsidian.infrastructure.logger import configure_logging

    log_file = tmp_path / "conversion.log"
    logger = configure_logging(log_file=log_file, level="DEBUG", quiet=True)
    logger.warning("file=%s", "a\nFORGED\x1b[31m")
    for handler in logger.handlers:
        handler.flush()

    logged = log_file.read_text(encoding="utf-8")
    assert r"a\nFORGED\x1b[31m" in logged
    assert "\nFORGED" not in logged
