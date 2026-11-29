"""xmind2obsidian - XMind -> Obsidian-ready Mermaid flowcharts.

Typical library usage::

    from xmind2obsidian import ConvertOptions, convert_file

    result = convert_file("plan.xmind", "vault/inbox", ConvertOptions(mode="flow"))
    print(result.success, result.outputs)
"""

from __future__ import annotations

__version__ = "1.0.0"

from .application import convert_directory, convert_file, convert_path
from .core.graph_builder import Graph, build_sheet_graphs
from .core.models import NodeType, Sheet, SourceFormat, TopicNode, XMindDocument
from .core.normalizer import Normalizer
from .core.options import ConvertOptions
from .core.rule_engine import RuleSet
from .infrastructure.report import BatchResult, FileResult, write_json_report

__all__ = [
    "BatchResult",
    "ConvertOptions",
    "FileResult",
    "Graph",
    "NodeType",
    "Normalizer",
    "RuleSet",
    "Sheet",
    "SourceFormat",
    "TopicNode",
    "XMindDocument",
    "build_sheet_graphs",
    "convert_directory",
    "convert_file",
    "convert_path",
    "write_json_report",
    "__version__",
]
