"""Application layer: single-file and batch conversion.

This module is the only place that wires adapters, IR, graphs and exporters
together. Both the CLI and library users call into it.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from .adapters import parse_xmind
from .core.errors import (
    DEEP_NESTING_ERROR_MESSAGE,
    InputNotFoundError,
    InvalidInputError,
    OutputWriteError,
    XMind2ObsidianError,
)
from .core.graph_builder import Graph, build_sheet_graphs
from .core.models import XMindDocument
from .core.normalizer import Normalizer
from .core.options import ConvertOptions
from .core.rule_engine import RuleEngine
from .core.validation import assert_valid_graph
from .exporters.json_ir import JsonIrExporter
from .exporters.markdown import MarkdownExporter
from .exporters.mermaid import MermaidRenderer
from .infrastructure.discovery import discover_xmind_files
from .infrastructure.file_writer import (
    StagedOutput,
    commit_staged,
    discard_staged,
    fit_filename,
    sanitize_filename,
    stage_text,
)
from .infrastructure.logger import get_logger
from .infrastructure.report import BatchResult, FileResult

logger = get_logger("convert")

#: Appended when a source yields no file at all, so a successful run cannot look
#: like a silent no-op (e.g. ``--format mmd`` when every block degrades to a list).
NO_OUTPUT_WARNING = (
    "本次没有生成任何产物：图块全部降级为嵌套列表，而当前输出格式不写列表内容"
    "（改用 --format md 或 both 可在笔记里保留）"
)


class OutputAllocator:
    """Assign unique output paths for one conversion run.

    Two sheets can share a title, sanitising can collapse different titles into
    one name, and a batch can hold same-named sources in different directories
    (``preserve_subdirs=False``). Without a run-wide view the later file silently
    replaces the earlier one, so every planned path goes through here.
    """

    def __init__(self, reserved: Iterable[str | Path] = ()) -> None:
        self._used: dict[str, Path] = {}
        self._reserved = {self._key(Path(path)) for path in reserved}

    def allocate(self, path: Path, *, overwrite: bool) -> tuple[Path, str | None]:
        base = Path(path)
        if self._free(base, allow_existing=overwrite):
            self._used[self._key(base)] = base
            return base, None
        base_key = self._key(base)
        in_run_conflict = base_key in self._used or base_key in self._reserved
        for index in range(2, 1000):
            candidate = base.with_name(f"{base.stem} ({index}){base.suffix}")
            # ``--overwrite`` licenses replacing *this run's* own target, never a
            # file the allocator stepped around: ``conversion-report (2).json``
            # may be a user's earlier conversion, and treating it as ours
            # silently destroyed it. Identical content is reused before we get
            # here (``find_identical``), so a re-run still stays idempotent.
            if self._free(candidate, allow_existing=False):
                self._used[self._key(candidate)] = candidate
                note = None
                if in_run_conflict:
                    note = f"输出文件名冲突，{base.name} 已改用 {candidate.name}"
                elif base.exists() and not overwrite:
                    # The name was taken on disk, so this is either a re-run of a
                    # changed map or a second source sharing a stem. Both used to
                    # produce "name (2).md" without a word.
                    note = (
                        f"已存在同名输出 {base.name}，本次写入 {candidate.name}；"
                        "若这是同一份导图的重跑，请加 --overwrite 覆盖旧文件"
                    )
                return candidate, note
        raise OutputWriteError(f"无法为 {base.name} 找到可用的输出文件名")

    def reuse_identical(self, path: Path, content: str) -> bool:
        """True when ``path`` already holds exactly ``content``: re-runs are idempotent."""
        base = Path(path)
        if self._key(base) in self._used or self._key(base) in self._reserved or not base.is_file():
            return False
        try:
            if base.read_bytes().decode("utf-8") != content:
                return False
        except (OSError, UnicodeDecodeError):
            return False
        self._used[self._key(base)] = base
        return True

    def claimed(self, path: Path) -> bool:
        """True when ``path`` is already taken by an output of this run."""
        key = self._key(Path(path))
        return key in self._used or key in self._reserved

    def find_identical(self, path: Path, content: str) -> Path | None:
        """Find ``path`` or a numbered sibling that already holds ``content``."""
        base = Path(path)
        if self.reuse_identical(base, content):
            return base
        for index in range(2, 1000):
            candidate = base.with_name(f"{base.stem} ({index}){base.suffix}")
            if self.reuse_identical(candidate, content):
                return candidate
        return None

    @staticmethod
    def _key(path: Path) -> str:
        return str(path.absolute()).casefold()

    def _free(self, path: Path, *, allow_existing: bool) -> bool:
        key = self._key(path)
        if key in self._used or key in self._reserved:
            return False
        return allow_existing or not path.exists()


def convert_file(
    input_path: str | Path,
    output_dir: str | Path,
    options: ConvertOptions | None = None,
    *,
    report_root: str | Path | None = None,
    allocator: OutputAllocator | None = None,
) -> FileResult:
    """Convert a single .xmind file.

    Never modifies the source file. Failures are captured in the returned
    :class:`FileResult` so callers can continue with the rest of a batch.
    ``allocator`` is shared by :func:`convert_directory` so every output of a
    batch is unique, not just the outputs of this one file.
    """
    opts = options or ConvertOptions()
    started = time.perf_counter()
    source = Path(input_path)
    output_root = Path(output_dir)
    result = FileResult(source=str(source))
    warnings: list[str] = []
    written: list[Path] = []
    owner = allocator or OutputAllocator()

    try:
        opts.validate()
        raw = parse_xmind(source, backend=opts.backend)
        document = Normalizer(
            rules=RuleEngine(opts.rules),
            empty_title_label=opts.empty_title_label,
        ).normalize(raw)

        graphs_by_sheet: dict[str, list[Graph]] = {}
        renderer = MermaidRenderer()
        for sheet in document.sheets:
            graphs = build_sheet_graphs(
                sheet, opts, measure_chars=lambda graph: len(renderer.render(graph))
            )
            for graph in graphs:
                assert_valid_graph(sheet, graph, mode=opts.mode)
            graphs_by_sheet[sheet.id] = graphs

        warnings = list(document.warnings)
        for sheet in document.sheets:
            warnings.extend(sheet.warnings)
            for graph in graphs_by_sheet[sheet.id]:
                warnings.extend(graph.warnings)

        plans = _render_outputs(document, graphs_by_sheet, source, output_root, opts)
        allocated: list[tuple[Path, str]] = []
        reused: list[Path] = []
        for path, content in plans:
            # Without overwrite, identical files are reused. With overwrite, the plain
            # name is simply rewritten; only a name clash inside this run falls back
            # to numbered siblings, and an unchanged sibling is reused as well, so
            # re-running the same input does not keep minting "(3)", "(4)", ...
            reuse = not opts.overwrite or owner.claimed(path)
            identical = owner.find_identical(path, content) if reuse else None
            if identical is not None:
                reused.append(identical)
                continue
            target, note = owner.allocate(path, overwrite=opts.overwrite)
            if note:
                warnings.append(note)
            allocated.append((target, content))

        staged: list[StagedOutput] = []
        try:
            for target, content in allocated:
                staged.append(stage_text(target, content, overwrite=opts.overwrite))
            written = reused + commit_staged(staged)
        except Exception:
            discard_staged(staged)
            raise

        result.status = "success"
        result.sheets = len(document.sheets)
        result.nodes = document.node_count
        result.relationships = document.relationship_count
        result.outputs = [
            _relative(path, Path(report_root) if report_root else output_root) for path in written
        ]
        result.warnings = warnings = list(dict.fromkeys(warnings))
        for warning in warnings:
            # Warnings are part of the result the user is told to read "in the log
            # and the report", so they must actually reach both.
            logger.warning("%s：%s", source.name, warning)
        if not written:
            result.warnings.append(NO_OUTPUT_WARNING)
            logger.warning("%s：%s", source.name, NO_OUTPUT_WARNING)
        logger.info(
            "转换成功 %s：%d sheet / %d 节点 / %d 关联 → %d 个文件",
            source.name,
            result.sheets,
            result.nodes,
            result.relationships,
            len(written),
        )
    except RecursionError:
        result.status = "failed"
        # Our own traversals are iterative; what still recurses is the standard
        # library's JSON decoder. Its ceiling is not a project constant: CPython
        # version and thread stack size decide it (the same 600-level file can
        # pass on one runner and fail on another), so the message must not name
        # a depth. XMind 8's XML never recurses here.
        result.error = DEEP_NESTING_ERROR_MESSAGE
        result.outputs = []
        result.warnings = warnings
        logger.error("转换失败 %s：%s", source.name, result.error)
    except Exception as exc:  # isolation is a hard requirement for batch jobs
        result.status = "failed"
        result.error = _describe(exc)
        result.outputs = []
        result.warnings = warnings
        logger.error("转换失败 %s：%s", source.name, result.error)
        if not isinstance(exc, XMind2ObsidianError):
            logger.exception("未预期异常 %s", source.name)
    finally:
        result.duration_ms = int((time.perf_counter() - started) * 1000)

    return result


def convert_directory(
    input_dir: str | Path,
    output_dir: str | Path,
    options: ConvertOptions | None = None,
    *,
    recursive: bool | None = None,
    allocator: OutputAllocator | None = None,
) -> BatchResult:
    """Convert every .xmind file under ``input_dir`` (one failure never stops the batch)."""
    opts = options or ConvertOptions()
    if recursive is not None:
        opts = replace(opts, recursive=recursive)
    opts.validate()

    base = Path(input_dir)
    output_root = Path(output_dir)
    files = discover_xmind_files(base, recursive=opts.recursive)

    results: list[FileResult] = []
    owner = allocator or OutputAllocator()
    for file_path in files:
        target_dir = output_root
        if opts.preserve_subdirs:
            try:
                target_dir = output_root / file_path.parent.relative_to(base)
            except ValueError:
                target_dir = output_root
        results.append(
            convert_file(file_path, target_dir, opts, report_root=output_root, allocator=owner)
        )

    batch = BatchResult(
        total_files=len(files),
        results=results,
        output_dir=str(output_root),
        mode=opts.mode,
    )
    if not files:
        batch.warnings.append("未找到任何 .xmind 文件")
        logger.warning("未找到任何 .xmind 文件：%s", base)

    logger.info(
        "批次完成：%d 个文件，成功 %d，失败 %d",
        batch.total_files,
        batch.success_count,
        batch.failed_count,
    )
    return batch


def convert_path(
    input_path: str | Path,
    output_dir: str | Path,
    options: ConvertOptions | None = None,
    *,
    allocator: OutputAllocator | None = None,
) -> BatchResult:
    """Convert a file or a directory and always return a :class:`BatchResult`."""
    path = Path(input_path)
    if not path.exists():
        raise InputNotFoundError(f"输入路径不存在：{path}")
    opts = options or ConvertOptions()
    if path.is_dir():
        return convert_directory(path, output_dir, opts, allocator=allocator)
    if path.suffix.lower() != ".xmind":
        raise InvalidInputError(f"输入文件不是 .xmind：{path.name}")
    result = convert_file(path, output_dir, opts, allocator=allocator)
    return BatchResult(
        total_files=1,
        results=[result],
        output_dir=str(output_dir),
        mode=opts.mode,
    )


# --------------------------------------------------------------------- outputs
def _render_outputs(
    document: XMindDocument,
    graphs_by_sheet: dict[str, list[Graph]],
    source: Path,
    output_root: Path,
    opts: ConvertOptions,
) -> list[tuple[Path, str]]:
    fmt = opts.output_format
    stem = sanitize_filename(source.stem, fallback="未命名")
    plans: list[tuple[Path, str]] = []
    md_exporter = MarkdownExporter(opts)
    renderer = MermaidRenderer()

    if fmt in ("md", "both"):
        if opts.split_sheets and len(document.sheets) > 1:
            for index, sheet in enumerate(document.sheets, start=1):
                sliced = XMindDocument(
                    source_path=document.source_path,
                    source_format=document.source_format,
                    sheets=[sheet],
                    warnings=list(document.warnings),
                )
                text = md_exporter.render(
                    sliced, source.name, {sheet.id: graphs_by_sheet[sheet.id]}
                ).text
                suffix = sanitize_filename(sheet.title, fallback=f"sheet {index}")
                plans.append((fit_filename(output_root / f"{stem} - {suffix}.md"), text))
        else:
            text = md_exporter.render(document, source.name, graphs_by_sheet).text
            plans.append((fit_filename(output_root / f"{stem}.md"), text))

    if fmt in ("mmd", "both"):
        multi_sheet = len(document.sheets) > 1
        for index, sheet in enumerate(document.sheets, start=1):
            blocks = graphs_by_sheet[sheet.id]
            suffix = ""
            if multi_sheet:
                suffix = " - " + sanitize_filename(sheet.title, fallback=f"sheet {index}")
            # A .mmd file holds exactly one diagram: a sheet split into several
            # branch graphs becomes one file per graph. A degraded block has no
            # diagram at all, so it is skipped (the note carries the list).
            for block_index, graph in enumerate(blocks, start=1):
                if graph.fallback:
                    continue
                block_suffix = ""
                if len(blocks) > 1:
                    block_suffix = " - " + sanitize_filename(
                        graph.block_title, fallback=f"branch {block_index}"
                    )
                text = renderer.render(graph).rstrip() + "\n"
                plans.append(
                    (fit_filename(output_root / f"{stem}{suffix}{block_suffix}.mmd"), text)
                )

    if fmt == "json":
        payload = JsonIrExporter(opts).render(document, source.name).text
        plans.append((fit_filename(output_root / f"{stem}.json"), payload))

    return plans


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _describe(exc: Exception) -> str:
    if isinstance(exc, XMind2ObsidianError):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"
