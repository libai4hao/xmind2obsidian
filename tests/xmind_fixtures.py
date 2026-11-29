"""Builders for synthetic .xmind archives used by the test suite.

The fixtures are generated on the fly so the repository carries no opaque
binaries and every test states exactly which XMind structure it exercises.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from xmind2obsidian.core.graph_builder import Graph
from xmind2obsidian.core.normalizer import Normalizer
from xmind2obsidian.core.options import ConvertOptions

LEGACY_MANIFEST = (
    '<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">'
    '<file-entry full-path="content.xml" media-type="text/xml"/>'
    "</manifest>"
)

PROJECT_ROOT = {
    "id": "root-1",
    "title": "项目规划",
    "notes": "根节点备注",
    "labels": ["规划"],
    "markers": ["priority-1"],
    "hyperlinks": ["https://example.com/plan"],
    "children": [
        {"id": "t-1", "title": "需求分析"},
        {
            "id": "t-2",
            "title": "是否通过审核？",
            "children": [
                {
                    "id": "t-2-1",
                    "title": "是",
                    "children": [{"id": "t-2-1-1", "title": "进入下一阶段"}],
                },
                {
                    "id": "t-2-2",
                    "title": "否",
                    "children": [{"id": "t-2-2-1", "title": "返回修改"}],
                },
            ],
        },
    ],
}

PROJECT_RELATIONSHIPS = [{"id": "r1", "source": "t-1", "target": "t-2", "title": "前置"}]


def _xml(value: str) -> str:
    return (
        value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def _topic_xml(topic: dict, indent: int) -> list[str]:
    pad = "  " * indent
    attrs = f' id="{_xml(topic["id"])}"' if topic.get("id") else ""
    lines = [f"{pad}<topic{attrs}>", f"{pad}  <title>{_xml(topic['title'])}</title>"]

    if topic.get("notes"):
        lines.append(f"{pad}  <notes><plain>{_xml(topic['notes'])}</plain></notes>")
    if topic.get("labels"):
        labels = "".join(f"<label>{_xml(label)}</label>" for label in topic["labels"])
        lines.append(f"{pad}  <labels>{labels}</labels>")
    if topic.get("markers"):
        refs = "".join(f'<marker-ref marker-id="{marker}"/>' for marker in topic["markers"])
        lines.append(f"{pad}  <marker-refs>{refs}</marker-refs>")
    if topic.get("hyperlinks"):
        extension = "".join(
            '<extension provider="org.xmind.ui.hyperlink">'
            f"<content>{_xml(link)}</content></extension>"
            for link in topic["hyperlinks"]
        )
        lines.append(f"{pad}  <extensions>{extension}</extensions>")

    attached = topic.get("children") or []
    detached = topic.get("detached_children") or []
    if attached or detached:
        lines.append(f"{pad}  <children>")
        for group, items in (("attached", attached), ("detached", detached)):
            if not items:
                continue
            lines.append(f'{pad}    <topics type="{group}">')
            for child in items:
                lines.extend(_topic_xml(child, indent + 3))
            lines.append(f"{pad}    </topics>")
        lines.append(f"{pad}  </children>")

    lines.append(f"{pad}</topic>")
    return lines


def write_legacy_xmind(path: Path, sheets: list[dict]) -> Path:
    """Write an XMind 8 style container (``content.xml``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" version="2.0">',
    ]
    for index, sheet in enumerate(sheets, start=1):
        lines.append(f'  <sheet id="{sheet.get("id", f"sheet-{index}")}">')
        lines.append(f"    <title>{_xml(sheet.get('title', ''))}</title>")
        lines.extend(_topic_xml(sheet["root"], indent=2))
        relationships = sheet.get("relationships") or []
        if relationships:
            lines.append("    <relationships>")
            for rel_index, relationship in enumerate(relationships, start=1):
                lines.append(
                    f'      <relationship id="rel-{rel_index}" '
                    f'end1="{_xml(str(relationship["source"]))}" '
                    f'end2="{_xml(str(relationship["target"]))}">'
                    f"<title>{_xml(relationship.get('title', ''))}</title>"
                    "</relationship>"
                )
            lines.append("    </relationships>")
        lines.append("  </sheet>")
    lines.append("</xmap-content>")

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", "\n".join(lines))
        archive.writestr(
            "meta.xml",
            '<meta xmlns="urn:xmind:xmap:xmlns:meta:2.0" version="2.0"/>',
        )
        archive.writestr("META-INF/manifest.xml", LEGACY_MANIFEST)
    return path


def _topic_json(topic: dict) -> dict:
    data: dict = {"id": topic.get("id"), "class": "topic", "title": topic["title"]}

    children = topic.get("children") or []
    detached = topic.get("detached_children") or []
    if children or detached:
        payload: dict = {}
        if children:
            payload["attached"] = [_topic_json(child) for child in children]
        if detached:
            payload["detached"] = [_topic_json(child) for child in detached]
        data["children"] = payload

    if topic.get("notes"):
        data["notes"] = {"plain": {"content": topic["notes"]}}
    elif topic.get("notes_html"):
        data["notes"] = {"html": {"content": topic["notes_html"]}}
    if topic.get("labels"):
        data["labels"] = list(topic["labels"])
    if topic.get("markers"):
        data["markers"] = [{"markerId": marker} for marker in topic["markers"]]
    if topic.get("hyperlinks"):
        data["href"] = topic["hyperlinks"][0]
    return data


def write_zen_xmind(
    path: Path,
    sheets: list[dict],
    *,
    creator_version: str = "12.0.0",
    raw_content: str | None = None,
) -> Path:
    """Write an XMind Zen / 2020+ / 2026 style container (``content.json``)."""
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = []
    for index, sheet in enumerate(sheets, start=1):
        entry: dict = {
            "id": sheet.get("id", f"sheet-{index}"),
            "class": "sheet",
            "title": sheet.get("title", ""),
            "rootTopic": _topic_json(sheet["root"]),
        }
        relationships = sheet.get("relationships") or []
        if relationships:
            entry["relationships"] = [
                {
                    "id": f"rel-{rel_index}",
                    "class": "relationship",
                    "end1Id": relationship["source"],
                    "end2Id": relationship["target"],
                    "title": relationship.get("title", ""),
                }
                for rel_index, relationship in enumerate(relationships, start=1)
            ]
        payload.append(entry)

    content = raw_content if raw_content is not None else json.dumps(payload, ensure_ascii=False)
    metadata = {
        "creator": {"name": "XMind", "version": creator_version},
        "activeSheetId": payload[0]["id"] if payload else "",
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", content)
        archive.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False))
        archive.writestr("manifest.json", json.dumps({"file-entries": {}}))
    return path


def load_document(path: Path, options: ConvertOptions | None = None):
    """Helper: file -> IR, honouring the rule set from ``options``."""
    from xmind2obsidian.adapters import parse_xmind
    from xmind2obsidian.core.rule_engine import RuleEngine

    graph_options = options or ConvertOptions()
    return Normalizer(
        rules=RuleEngine(graph_options.rules),
        empty_title_label=graph_options.empty_title_label,
    ).normalize(parse_xmind(path))


def build_graphs(path: Path, options: ConvertOptions | None = None) -> list[Graph]:
    """Helper for exporter tests: file -> IR -> graphs."""
    from xmind2obsidian.core.graph_builder import build_sheet_graphs

    document = load_document(path, options)
    graph_options = options or ConvertOptions()
    graphs: list[Graph] = []
    for sheet in document.sheets:
        graphs.extend(build_sheet_graphs(sheet, graph_options))
    return graphs
