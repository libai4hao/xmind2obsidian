"""JSON IR exporter - makes the intermediate representation reusable by others."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from ..core.graph_builder import Graph
from ..core.models import Sheet, TopicNode, XMindDocument
from ..core.options import ConvertOptions
from .base import Exporter, RenderResult


def _topic_to_dict(node: TopicNode) -> dict:
    return {
        "id": node.id,
        "source_id": node.source_id,
        "title": node.title,
        "parent_id": node.parent_id,
        "children": list(node.children),
        "depth": node.depth,
        "node_type": node.node_type.value,
        "notes": node.notes,
        "labels": list(node.labels),
        "markers": list(node.markers),
        "hyperlinks": list(node.hyperlinks),
    }


def _sheet_to_dict(sheet: Sheet) -> dict:
    return {
        "id": sheet.id,
        "source_id": sheet.source_id,
        "title": sheet.title,
        "root_id": sheet.root_id,
        "nodes": [_topic_to_dict(node) for node in sheet.iter_nodes()],
        "relationships": [
            {
                "id": relationship.id,
                "source_id": relationship.source_id,
                "target_id": relationship.target_id,
                "source_xmind_id": relationship.source_xmind_id,
                "target_xmind_id": relationship.target_xmind_id,
                "title": relationship.title,
                "relationship_type": relationship.relationship_type,
            }
            for relationship in sheet.relationships
        ],
        "warnings": list(sheet.warnings),
    }


class JsonIrExporter(Exporter):
    name = "json-ir"
    extension = ".json"

    def __init__(self, options: ConvertOptions | None = None) -> None:
        super().__init__(options)

    def render(
        self,
        document: XMindDocument,
        source_name: str,
        sheet_graphs: Mapping[str, list[Graph]] | None = None,
    ) -> RenderResult:
        payload = {
            "converter": "xmind2obsidian",
            "version": _version(),
            "source": Path(document.source_path).name,
            "source_format": document.source_format.value,
            "sheets": [_sheet_to_dict(sheet) for sheet in document.sheets],
            "warnings": list(document.warnings),
        }
        return RenderResult(
            text=json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            warnings=list(document.warnings),
        )


def _version() -> str:
    from .. import __version__

    return __version__
