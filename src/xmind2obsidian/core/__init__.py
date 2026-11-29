"""Core conversion layer: IR models, normaliser, graph builder, rules.

Importing this package must stay free of I/O side effects so the core can be
embedded in other tools.
"""

from __future__ import annotations

from .errors import (
    CorruptedFileError,
    GraphValidationError,
    InputNotFoundError,
    InvalidInputError,
    OutputWriteError,
    ParseError,
    UnsupportedFormatError,
    XMind2ObsidianError,
)
from .graph_builder import Graph, GraphBuilder, GraphEdge, GraphNode, build_sheet_graphs
from .mermaid_escaper import MermaidEscaper
from .models import (
    NodeType,
    Relationship,
    Sheet,
    SourceFormat,
    TopicNode,
    XMindDocument,
)
from .normalizer import Normalizer
from .options import ConvertOptions
from .rule_engine import DEFAULT_RULES, RuleEngine, RuleSet
from .validation import assert_valid_graph, validate_graph

__all__ = [
    "ConvertOptions",
    "DEFAULT_RULES",
    "Graph",
    "GraphBuilder",
    "GraphEdge",
    "GraphNode",
    "GraphValidationError",
    "MermaidEscaper",
    "NodeType",
    "Normalizer",
    "Relationship",
    "RuleEngine",
    "RuleSet",
    "Sheet",
    "SourceFormat",
    "TopicNode",
    "XMind2ObsidianError",
    "XMindDocument",
    "assert_valid_graph",
    "build_sheet_graphs",
    "validate_graph",
    "CorruptedFileError",
    "InputNotFoundError",
    "InvalidInputError",
    "OutputWriteError",
    "ParseError",
    "UnsupportedFormatError",
]
