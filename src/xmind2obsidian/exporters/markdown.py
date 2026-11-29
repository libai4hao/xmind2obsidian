"""Obsidian Markdown writer.

One .xmind file becomes one note: front matter for traceability, one
``mermaid`` block per sheet (or per top-level branch when a sheet is huge), a
short conversion summary, optional notes and the XMind -> Mermaid id map.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from ..core.graph_builder import Graph, build_sheet_graphs
from ..core.models import Sheet, XMindDocument
from ..core.options import ConvertOptions
from .base import Exporter, RenderResult
from .mermaid import MermaidRenderer


def _yaml_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _heading(value: str) -> str:
    return " ".join(value.split())


def _cell(value: str | None) -> str:
    if value is None:
        return "-"
    return " ".join(value.split()).replace("|", "\\|") or "-"


class MarkdownExporter(Exporter):
    name = "markdown"
    extension = ".md"

    def __init__(self, options: ConvertOptions | None = None) -> None:
        super().__init__(options)
        self.renderer = MermaidRenderer()

    def render(
        self,
        document: XMindDocument,
        source_name: str,
        sheet_graphs: Mapping[str, list[Graph]] | None = None,
    ) -> RenderResult:
        warnings: list[str] = []
        stem = Path(source_name).stem or "未命名"
        lines: list[str] = self._front_matter(document, source_name)

        lines.extend([f"# {_heading(stem)}", ""])
        lines.append(
            f"> 由 xmind2obsidian 从 `{_heading(source_name)}` 转换生成，请勿直接反写原文件。"
        )
        lines.append("")

        for sheet in document.sheets:
            graphs = (sheet_graphs or {}).get(sheet.id)
            if graphs is None:
                graphs = build_sheet_graphs(sheet, self.options)
            lines.extend(
                self._render_sheet(sheet, graphs, source_name, document.source_format.value)
            )
            warnings.extend(sheet.warnings)
            for graph in graphs:
                warnings.extend(graph.warnings)

        if document.warnings:
            lines.extend(["## 转换警告", ""])
            for warning in document.warnings:
                lines.append(f"- {_heading(warning)}")
            lines.append("")

        return RenderResult(text="\n".join(lines).rstrip() + "\n", warnings=warnings)

    # ------------------------------------------------------------ front matter
    def _front_matter(self, document: XMindDocument, source_name: str) -> list[str]:
        lines = ["---", "type: xmind-flowchart", f"source: {_yaml_string(source_name)}"]
        lines.append(f"format: {document.source_format.value}")
        lines.append(f"mode: {self.options.mode}")
        lines.append(f"direction: {self.options.direction}")
        lines.append(f"sheets: {len(document.sheets)}")
        lines.append("converter: xmind2obsidian")
        if self.options.include_timestamp:
            stamp = datetime.now(UTC).isoformat(timespec="seconds")
            lines.append(f'converted_at: "{stamp}"')
        lines.extend(["---", ""])
        return lines

    # ------------------------------------------------------------------ sheet
    def _render_sheet(
        self,
        sheet: Sheet,
        graphs: list[Graph],
        source_name: str,
        source_format: str,
    ) -> list[str]:
        lines: list[str] = [f"## {_heading(sheet.title)}", ""]

        split = len(graphs) > 1
        for graph in graphs:
            if split:
                block = graph.block_title or "未命名分支"
                lines.extend([f"### 分支：{_heading(block)}", ""])
            lines.extend(["```mermaid", self.renderer.render(graph), "```", ""])

        lines.extend(["### 转换信息", ""])
        lines.append(f"- 原始文件：`{_heading(source_name)}`")
        lines.append(f"- Sheet：`{_heading(sheet.title)}`（{source_format}）")
        lines.append(f"- 节点数量：{sheet.node_count}")
        graph_nodes = sum(len(graph.nodes) for graph in graphs)
        merged = {merged_id for graph in graphs for merged_id in graph.merged_ids}
        if merged:
            lines.append(f"- 图中节点：{graph_nodes}（{len(merged)} 个条件标签已并入边标签）")
        lines.append(f"- 关联关系：{sheet.relationship_count}")
        lines.append(f"- 转换模式：{self.options.mode}")
        if split:
            lines.append(f"- 图表分块：{len(graphs)}（按顶层分支拆分）")
        lines.append("")

        if self.options.include_id_map:
            lines.extend(self._id_map(sheet, graphs))
        lines.extend(self._notes_section(sheet, graphs))
        lines.extend(self._extra_section(sheet, graphs))
        return lines

    # ------------------------------------------------------------- sub-sections
    def _id_map(self, sheet: Sheet, graphs: list[Graph]) -> list[str]:
        ids: dict[str, str] = {}
        for graph in graphs:
            for node in graph.nodes:
                ids.setdefault(node.internal_id, node.id)

        lines = ["### 节点 ID 映射", "", "| Mermaid ID | XMind ID | 节点类型 | 文本 |"]
        lines.append("|---|---|---|---|")
        for node in sheet.iter_nodes():
            mermaid_id = ids.get(node.id)
            if mermaid_id is None:
                lines.append(
                    f"| （条件标签） | {_cell(node.source_id)} | {node.node_type.value} "
                    f"| {_cell(node.title)} |"
                )
                continue
            lines.append(
                f"| {mermaid_id} | {_cell(node.source_id)} | {node.node_type.value} "
                f"| {_cell(node.title)} |"
            )
        lines.append("")
        return lines

    @staticmethod
    def _notes_section(sheet: Sheet, graphs: list[Graph]) -> list[str]:
        ids = {node.internal_id: node.id for graph in graphs for node in graph.nodes}
        noted = [node for node in sheet.iter_nodes() if node.notes and node.id in ids]
        if not noted:
            return []

        lines = ["### 节点备注", ""]
        for node in noted:
            body = (node.notes or "").replace("\n", "\n  ")
            lines.append(f"- **{ids[node.id]} · {_heading(node.title)}**：{body}")
        lines.append("")
        return lines

    @staticmethod
    def _extra_section(sheet: Sheet, graphs: list[Graph]) -> list[str]:
        ids = {node.internal_id: node.id for graph in graphs for node in graph.nodes}
        items: list[str] = []
        for node in sheet.iter_nodes():
            if node.id not in ids:
                continue
            details: list[str] = []
            if node.labels:
                details.append("标签：" + "、".join(node.labels))
            if node.markers:
                details.append("标记：" + "、".join(node.markers))
            if node.hyperlinks:
                details.append("链接：" + "、".join(node.hyperlinks))
            if details:
                items.append(
                    f"- **{ids[node.id]} · {_heading(node.title)}**：" + "；".join(details)
                )
        if not items:
            return []
        return ["### 节点附加信息", "", *items, ""]
