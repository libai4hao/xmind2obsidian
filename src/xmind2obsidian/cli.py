"""Command line interface.

``convert`` is the only command most users need; ``info`` is the debugging
companion that tells you what the parser sees before rendering anything.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .adapters import parse_xmind
from .application import OutputAllocator, convert_path
from .core.errors import (
    DEEP_NESTING_ERROR_MESSAGE,
    InputNotFoundError,
    InvalidInputError,
    XMind2ObsidianError,
)
from .core.options import (
    VALID_BACKENDS,
    VALID_DIRECTIONS,
    VALID_FORMATS,
    VALID_MODES,
    ConvertOptions,
)
from .core.rule_engine import RuleEngine
from .infrastructure.config import load_config
from .infrastructure.logger import configure_logging, make_streams_resilient, terminal_safe
from .infrastructure.report import write_json_report

REPORT_NAME = "conversion-report.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xmind2obsidian",
        description="把 XMind 思维导图转换为 Obsidian 可直接渲染的 Mermaid 流程图笔记。",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    convert = subparsers.add_parser("convert", help="转换 .xmind 文件或目录")
    convert.add_argument("-i", "--input", required=True, type=Path, help="输入文件或目录")
    convert.add_argument("-o", "--output", required=True, type=Path, help="输出目录")
    convert.add_argument("--direction", choices=VALID_DIRECTIONS, help="图方向（默认 TD）")
    convert.add_argument("--mode", choices=VALID_MODES, help="tree 保留结构 / flow 增强判断分支")
    convert.add_argument("--format", choices=VALID_FORMATS, help="md / mmd / both / json")
    convert.add_argument(
        "--recursive",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="递归扫描子目录",
    )
    convert.add_argument(
        "--split-sheets",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="一个 Sheet 输出一个文件",
    )
    convert.add_argument(
        "--preserve-subdirs",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="保留源目录结构",
    )
    convert.add_argument(
        "--overwrite",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="允许覆盖同名输出",
    )
    convert.add_argument(
        "--id-map",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="在笔记内附加节点 ID 映射表",
    )
    convert.add_argument(
        "--timestamp",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="在 front matter 写入转换时间（默认关闭以保证可复现）",
    )
    convert.add_argument(
        "--split-large-sheets",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="超大 Sheet 按顶层分支拆图",
    )
    convert.add_argument("--max-nodes", type=int, help="单图节点上限（默认 300）")
    convert.add_argument("--max-edges", type=int, help="单图边上限（默认 500，Mermaid 默认值）")
    convert.add_argument(
        "--max-chars", type=int, help="单图字符上限（默认 50000，Mermaid maxTextSize）"
    )
    convert.add_argument("--backend", choices=VALID_BACKENDS, help="解析后端")
    convert.add_argument(
        "--report",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="生成 conversion-report.json",
    )
    convert.add_argument("--config", type=Path, help="TOML 配置文件")
    convert.add_argument("--log-dir", type=Path, help="日志目录（默认 <output>/logs）")
    convert.add_argument("--log-level", help="DEBUG / INFO / WARNING / ERROR")
    convert.add_argument("--quiet", action="store_true", help="不在控制台输出日志")

    info = subparsers.add_parser("info", help="只解析、不渲染，打印结构摘要")
    info.add_argument("input", type=Path, help=".xmind 文件")
    info.add_argument("--json", action="store_true", help="以 JSON 输出摘要")
    info.add_argument("--backend", choices=VALID_BACKENDS, default="auto")
    return parser


def main(argv: list[str] | None = None) -> int:
    # Help text and every status line are Chinese: a legacy console codepage must
    # not turn a finished conversion into a UnicodeEncodeError traceback.
    make_streams_resilient()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 2
    try:
        if args.command == "info":
            return _run_info(args)
        return _run_convert(args)
    except RecursionError:
        # The JSON decoder used by some XMind Zen files is recursive. Keep the
        # info command as friendly as convert_path, rather than exposing a traceback.
        print(f"错误：{terminal_safe(DEEP_NESTING_ERROR_MESSAGE)}", file=sys.stderr)
        return 1
    except (InputNotFoundError, InvalidInputError) as exc:
        # Path / config / option errors are user input errors: no traceback, code 2.
        print(f"错误：{terminal_safe(exc)}", file=sys.stderr)
        return 2
    except XMind2ObsidianError as exc:
        # A readable input or output could not be converted: report, code 1.
        print(f"错误：{terminal_safe(exc)}", file=sys.stderr)
        return 1
    except OSError as exc:
        # Log directory / report writing can still fail outside the per-file guard.
        print(f"错误：{terminal_safe(exc)}", file=sys.stderr)
        return 1


def _run_convert(args: argparse.Namespace) -> int:
    options = ConvertOptions()
    log_level = "INFO"
    log_dir: Path | None = None
    unknown_config_keys: tuple[str, ...] = ()

    if args.config:
        loaded = load_config(args.config)
        options = loaded.options
        log_level = loaded.log_level
        unknown_config_keys = loaded.unknown_keys
        if loaded.log_dir:
            log_dir = Path(loaded.log_dir)

    options = _overlay(options, args)
    options.validate()

    # Validate the input before anything is created: the log directory used to be
    # created (inside <output>/logs) even when the input path did not exist.
    if not args.input.exists():
        raise InputNotFoundError(f"输入路径不存在：{args.input}")
    if args.input.is_file() and args.input.suffix.lower() != ".xmind":
        # Match convert_path validation before configure_logging creates output/logs.
        raise InvalidInputError(f"输入文件不是 .xmind：{args.input.name}")

    target_log_dir = args.log_dir or log_dir or (args.output / "logs")
    logger = configure_logging(
        log_file=target_log_dir / "conversion.log",
        level=args.log_level or log_level,
        quiet=args.quiet,
    )
    for key in unknown_config_keys:
        logger.warning("配置项 %s 不在支持的键列表中，已按默认值处理（请检查拼写）", key)

    allocator = OutputAllocator([args.output / REPORT_NAME]) if options.report else None
    batch = convert_path(args.input, args.output, options, allocator=allocator)

    if options.report:
        report_path = write_json_report(batch, args.output / REPORT_NAME)
        print(f"报告：{terminal_safe(report_path)}")

    print(f"共 {batch.total_files} 个文件：成功 {batch.success_count}，失败 {batch.failed_count}")
    for result in batch.results:
        name = terminal_safe(Path(result.source).name)
        if result.success:
            outputs = terminal_safe("、".join(result.outputs)) if result.outputs else "（无输出）"
            print(f"  [OK] {name} → {outputs}")
        else:
            print(f"  [FAIL] {name}：{terminal_safe(result.error)}")
    for warning in batch.warnings:
        print(f"  提示：{terminal_safe(warning)}")

    if batch.total_files == 0:
        # Nothing was converted: treat it as an input problem, not success.
        print(f"错误：{terminal_safe(args.input)} 下没有可转换的 .xmind 文件", file=sys.stderr)
        return 2
    return 0 if batch.failed_count == 0 else 1


def _run_info(args: argparse.Namespace) -> int:
    raw = parse_xmind(args.input, backend=args.backend)
    engine = RuleEngine()
    summary = {
        "source": args.input.name,
        "format": raw.source_format,
        "sheets": [
            {
                "title": sheet.title,
                "source_id": sheet.source_id,
                "nodes": _count_nodes(sheet.root),
                "relationships": len(sheet.relationships),
                "decisions": _count_decisions(sheet.root, engine),
            }
            for sheet in raw.sheets
        ],
        "warnings": raw.warnings,
    }

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    print(f"文件：{terminal_safe(summary['source'])}")
    print(f"格式：{summary['format']}")
    for index, sheet in enumerate(summary["sheets"], start=1):
        print(
            f"  Sheet {index}：{terminal_safe(sheet['title'])}（节点 {sheet['nodes']}，"
            f"关联 {sheet['relationships']}，判断节点 {sheet['decisions']}）"
        )
    for warning in summary["warnings"]:
        print(f"  警告：{terminal_safe(warning)}")
    return 0


def _count_nodes(topic) -> int:
    total = 0
    stack = [topic]
    while stack:
        current = stack.pop()
        total += 1
        stack.extend(current.children)
    return total


def _count_decisions(topic, engine: RuleEngine) -> int:
    total = 0
    stack = [topic]
    while stack:
        current = stack.pop()
        if (
            engine.classify(current.title, is_root=current is topic, markers=current.markers).value
            == "decision"
        ):
            total += 1
        stack.extend(current.children)
    return total


def _overlay(options: ConvertOptions, args: argparse.Namespace) -> ConvertOptions:
    """Apply explicit CLI flags on top of defaults / config file."""
    pairs = [
        ("direction", "direction"),
        ("mode", "mode"),
        ("format", "output_format"),
        ("recursive", "recursive"),
        ("split_sheets", "split_sheets"),
        ("preserve_subdirs", "preserve_subdirs"),
        ("overwrite", "overwrite"),
        ("id_map", "include_id_map"),
        ("timestamp", "include_timestamp"),
        ("split_large_sheets", "split_large_sheets"),
        ("max_nodes", "max_nodes_per_graph"),
        ("max_edges", "max_edges_per_graph"),
        ("max_chars", "max_chars_per_graph"),
        ("backend", "backend"),
        ("report", "report"),
    ]
    for argument, attribute in pairs:
        value = getattr(args, argument, None)
        if value is not None:
            setattr(options, attribute, value)
    return options
