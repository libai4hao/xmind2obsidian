"""Application layer: single-file and batch conversion.

This module is the only place that wires adapters, IR, graphs and exporters
together. Both the CLI and library users call into it.
"""

from __future__ import annotations

import time
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

from .adapters import parse_xmind
from .core.errors import InputNotFoundError, InvalidInputError, XMind2ObsidianError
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
from .infrastructure.file_writer import atomic_write_text, sanitize_filename
from .infrastructure.logger import get_logger
from .infrastructure.report import BatchResult, FileResult

logger = get_logger("convert")


def convert_file(
    input_path: str | Path,
    output_dir: str | Path,
    options: ConvertOptions | None = None,
    *,
    report_root: str | Path | None = None,
) -> FileResult:
    """Convert a single .xmind file.

    Never modifies the source file. Failures are captured in the returned
    :class:`FileResult` so callers can continue with the rest of a batch.
    """
    opts = options or ConvertOptions()
    started = time.perf_counter()
    source = Path(input_path)
    output_root = Path(output_dir)
    result = FileResult(source=str(source))
    warnings: list[str] = []
    written: list[Path] = []
    created: list[Path] = []

    try:
        opts.validate()
        raw = parse_xmind(source, backend=opts.backend)
        document = Normalizer(
            rules=RuleEngine(opts.rules),
            empty_title_label=opts.empty_title_label,
        ).normalize(raw)

        graphs_by_sheet: dict[str, list[Graph]] = {}
        for sheet in document.sheets:
            graphs = build_sheet_graphs(sheet, opts)
            for graph in graphs:
                assert_valid_graph(sheet, graph, mode=opts.mode)
            graphs_by_sheet[sheet.id] = graphs

        warnings = list(document.warnings)
        for sheet in document.sheets:
            warnings.extend(sheet.warnings)
            for graph in graphs_by_sheet[sheet.id]:
                warnings.extend(graph.warnings)

        plans = _render_outputs(document, graphs_by_sheet, source, output_root, opts)
        for path, content in plans:
            requested = Path(path)
            existed = requested.exists()
            target = atomic_write_text(requested, content, overwrite=opts.overwrite)
            written.append(target)
            if not existed or target != requested:
                created.append(target)

        result.status = "success"
        result.sheets = len(document.sheets)
        result.nodes = document.node_count
        result.relationships = document.relationship_count
        result.outputs = [
            _relative(path, Path(report_root) if report_root else output_root) for path in written
        ]
        result.warnings = warnings
        logger.info(
            "转换成功 %s：%d sheet / %d 节点 / %d 关联 → %d 个文件",
            source.name,
            result.sheets,
            result.nodes,
            result.relationships,
            len(written),
        )
    except Exception as exc:  # isolation is a hard requirement for batch jobs
        for target in created:
            with suppress(OSError):
                target.unlink()
        result.status = "failed"
        result.error = _describe(exc)
        result.outputs = [
            _relative(path, Path(report_root) if report_root else output_root)
            for path in written
            if path.exists()
        ]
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
    for file_path in files:
        target_dir = output_root
        if opts.preserve_subdirs:
            try:
                target_dir = output_root / file_path.parent.relative_to(base)
            except ValueError:
                target_dir = output_root
        results.append(convert_file(file_path, target_dir, opts, report_root=output_root))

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
) -> BatchResult:
    """Convert a file or a directory and always return a :class:`BatchResult`."""
    path = Path(input_path)
    if not path.exists():
        raise InputNotFoundError(f"输入路径不存在：{path}")
    opts = options or ConvertOptions()
    if path.is_dir():
        return convert_directory(path, output_dir, opts)
    if path.suffix.lower() != ".xmind":
        raise InvalidInputError(f"输入文件不是 .xmind：{path.name}")
    result = convert_file(path, output_dir, opts)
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
                plans.append((output_root / f"{stem} - {suffix}.md", text))
        else:
            text = md_exporter.render(document, source.name, graphs_by_sheet).text
            plans.append((output_root / f"{stem}.md", text))

    if fmt in ("mmd", "both"):
        multi_sheet = len(document.sheets) > 1
        for index, sheet in enumerate(document.sheets, start=1):
            blocks = graphs_by_sheet[sheet.id]
            text = "\n\n".join(renderer.render(graph) for graph in blocks).rstrip() + "\n"
            suffix = ""
            if multi_sheet:
                suffix = " - " + sanitize_filename(sheet.title, fallback=f"sheet {index}")
            plans.append((output_root / f"{stem}{suffix}.mmd", text))

    if fmt == "json":
        payload = JsonIrExporter(opts).render(document, source.name).text
        plans.append((output_root / f"{stem}.json", payload))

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
