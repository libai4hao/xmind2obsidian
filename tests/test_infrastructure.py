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


def test_discovery_accepts_a_single_file(tmp_path: Path) -> None:
    file = tmp_path / "单文件.xmind"
    file.write_text("x", encoding="utf-8")

    assert discover_xmind_files(file) == [file]


def test_stage_text_gives_up_after_too_many_collisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.infrastructure import file_writer

    target = tmp_path / "note.md"

    def always_taken(_target: Path) -> None:
        raise FileExistsError

    def same_name(path: Path, *, start: int = 2, limit: int = 999) -> Path:
        return path

    monkeypatch.setattr(file_writer, "_reserve", always_taken)
    monkeypatch.setattr(file_writer, "unique_path", same_name)

    with pytest.raises(OutputWriteError, match="找到可用的文件名"):
        file_writer.stage_text(target, "content")


def test_reserve_reports_a_permission_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xmind2obsidian.infrastructure import file_writer

    def denied(*_args: object, **_kwargs: object) -> int:
        raise PermissionError(13, "denied")

    monkeypatch.setattr(file_writer.os, "open", denied)

    with pytest.raises(OutputWriteError, match="无法创建输出文件"):
        file_writer.stage_text(tmp_path / "note.md", "content")


def test_commit_survives_a_missing_backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from xmind2obsidian.infrastructure import file_writer

    target = tmp_path / "note.md"
    target.write_text("旧内容", encoding="utf-8")
    staged = file_writer.stage_text(target, "新内容", overwrite=True)
    # The previous file vanishes between the move-aside and the restore.
    monkeypatch.setattr(file_writer.os, "replace", _fail_second_replace(file_writer.os.replace))

    with pytest.raises(OutputWriteError):
        file_writer.commit_staged([staged])

    assert not staged.temp.exists()


def _fail_second_replace(original):
    state = {"calls": 0}

    def wrapper(source, destination):
        state["calls"] += 1
        if state["calls"] == 2:
            Path(source).unlink(missing_ok=True)
            raise OSError("注入的写入失败")
        return original(source, destination)

    return wrapper


def test_terminal_safe_escapes_control_characters() -> None:
    from xmind2obsidian.infrastructure.logger import terminal_safe

    assert terminal_safe("a\nb\tc\rd") == r"a\nb\tc\rd"
    assert terminal_safe("\x1b[31m") == r"\x1b[31m"
    assert terminal_safe("正常") == "正常"


def test_quiet_logging_without_a_file_uses_a_null_handler() -> None:
    import logging

    from xmind2obsidian.infrastructure import logger as logger_module

    logger = logging.getLogger(logger_module.LOGGER_NAME)
    saved = list(logger.handlers)
    for handler in saved:
        logger.removeHandler(handler)
    try:
        configured = logger_module.configure_logging(level="INFO", quiet=True)
        assert len(configured.handlers) == 1
        assert isinstance(configured.handlers[0], logging.NullHandler)
        assert logger_module.get_logger("demo").name == "xmind2obsidian.demo"
        assert logger_module.get_logger().name == "xmind2obsidian"
    finally:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
        for handler in saved:
            logger.addHandler(handler)


def test_log_level_accepts_an_integer_and_rejects_a_name() -> None:
    import logging

    from xmind2obsidian.infrastructure.logger import configure_logging

    assert configure_logging(level=logging.WARNING, quiet=True).level == logging.WARNING
    with pytest.raises(InvalidInputError, match="未知日志级别"):
        configure_logging(level="LOUD", quiet=True)


def test_file_handler_formats_exceptions(tmp_path: Path) -> None:
    from xmind2obsidian.infrastructure.logger import configure_logging

    log_file = tmp_path / "logs" / "conversion.log"
    logger = configure_logging(log_file=log_file, level="DEBUG")
    try:
        try:
            raise ValueError("坏掉了")
        except ValueError:
            logger.exception("失败")
    finally:
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)

    text = log_file.read_text(encoding="utf-8")
    assert "失败" in text
    assert "ValueError" in text
