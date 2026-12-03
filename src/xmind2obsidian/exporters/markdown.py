"""Obsidian Markdown writer.

One .xmind file becomes one note: front matter for traceability, one
``mermaid`` block per sheet (or per top-level branch when a sheet is huge), a
short conversion summary, optional notes and the XMind -> Mermaid id map.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from ..core.graph_builder import Graph, build_sheet_graphs
from ..core.models import Sheet, XMindDocument
from ..core.options import ConvertOptions
from .base import Exporter, RenderResult
from .mermaid import MermaidRenderer

#: Characters JSON leaves raw but YAML forbids or reads as a line break: the C1
#: range (``\x7f``-``\x9f``, including NEL) plus the Unicode line/paragraph
#: separators, which a double-quoted scalar would fold into a space.
_YAML_UNSAFE = re.compile(r"[\x7f-\x9f\u2028\u2029]")


def _yaml_string(value: str) -> str:
    """Encode a YAML double-quoted scalar, including control characters.

    JSON string literals are a compatible subset of YAML double-quoted scalar
    syntax and correctly escape quotes, backslashes, newlines and tabs. The
    remaining characters that JSON leaves literal are escaped explicitly, so the
    value round-trips through a YAML 1.1 or 1.2 reader unchanged.
    """
    encoded = json.dumps(value, ensure_ascii=False)
    return _YAML_UNSAFE.sub(lambda match: f"\\u{ord(match.group()):04x}", encoded)


#: ``&name;`` / ``&#NN;`` that would otherwise be rendered as a character.
_ENTITY_LIKE = re.compile(r"&(#?\w+;)")
#: Entities that already encode an ampersand; escaping them again would show
#: ``&amp;amp;`` in the note.
_ALREADY_AMP = ("amp;", "#38;", "#x26;")
_LIST_MARKER = re.compile(r"^(\s*)(?:([-*+])|(\d+)([.)]))(?=\s)")
_HASH_TOKEN = re.compile(r"(^|(?<=\s))#(?=\S)")
#: A line made only of ``-``/``=``/``*``/``_`` would turn into a rule or a
#: setext heading and restyle the line above it.
_BLOCK_RULE = re.compile(r"^(\s*)([-=*_])(?:\s*\2){2,}\s*$")
_LEADING_PIPE = re.compile(r"^(\s*)\|")
_UNDERSCORE_EMPHASIS = re.compile(r"(?<!\w)(_+)(?=\S)(.+?)(?<=\S)\1(?!\w)")
#: Characters that make a Markdown autolink impossible; such URLs keep the text form.
_AUTOLINK_UNSAFE = re.compile(r"[\s<>]")
#: How deep the degraded outline is indented; deeper levels keep their number.
_MAX_LIST_INDENT = 8


def _escape_text(value: str) -> str:
    """Escape HTML so a note/title cannot inject markup into the Markdown vault.

    ``&`` is only escaped when it would render as an entity; plain text such as
    ``A&B`` stays readable and searchable in source mode, and an existing
    ``&amp;`` is left alone instead of becoming ``&amp;amp;``.
    """

    def _amp(match: re.Match[str]) -> str:
        entity = match.group(1).casefold()
        if entity in _ALREADY_AMP:
            return match.group(0)
        return "&amp;" + match.group(1)

    return _ENTITY_LIKE.sub(_amp, value).replace("<", "&lt;").replace(">", "&gt;")


def _escape_underscore_emphasis(value: str) -> str:
    """Escape paired emphasis delimiters without changing intraword names.

    Identifiers such as ``c_symbol_heart`` are common XMind marker names and
    must remain unchanged; CommonMark does not treat their underscores as
    emphasis delimiters.
    """

    def escape_pair(match: re.Match[str]) -> str:
        marker = match.group(1)
        escaped = "".join("\\" + char for char in marker)
        return f"{escaped}{match.group(2)}{escaped}"

    return _UNDERSCORE_EMPHASIS.sub(escape_pair, value)


def _escape_note(value: str) -> str:
    """Neutralise Markdown / Obsidian syntax inside free-form note text.

    Notes are untrusted: an unclosed code fence would swallow the rest of the
    note, ``#tag`` / ``[[link]]`` would become live vault objects, a line of
    ``---`` would turn the line above into a heading, and a leading ``|`` would
    start a table.
    """
    lines: list[str] = []
    for line in _escape_text(value).split("\n"):
        line = line.replace("\\", "\\\\")
        line = _LIST_MARKER.sub(
            lambda m: (
                m.group(1) + (f"\\{m.group(2)}" if m.group(2) else f"{m.group(3)}\\{m.group(4)}")
            ),
            line,
        )
        rule = _BLOCK_RULE.match(line)
        if rule:
            line = line.replace(rule.group(2), "\\" + rule.group(2), 1)
        line = _LEADING_PIPE.sub(r"\1\\|", line)
        line = line.replace("`", "\\`").replace("[", "\\[").replace("]", "\\]")
        line = (
            line.replace("%%", "\\%\\%")
            .replace("$$", "\\$\\$")
            .replace("*", "\\*")
            .replace("~", "\\~")
        )
        line = _HASH_TOKEN.sub(r"\\#", line)
        line = _escape_underscore_emphasis(line)
        lines.append(line)
    return "\n".join(lines)


def _escape_inline(value: str, *, tags: bool = True) -> str:
    """Defuse Obsidian/Markdown inline syntax in titles, cells and metadata.

    Outside the Mermaid block, ``[[wikilinks]]``, ``#tags``, ``%%comments%%``
    and backticks would become live vault objects. ``tags=False`` keeps ``#``
    intact for URLs with fragments.
    """
    text = _escape_text(value).replace("\\", "\\\\")
    text = text.replace("[", "\\[").replace("]", "\\]").replace("`", "\\`")
    text = text.replace("*", "\\*").replace("~", "\\~")
    text = _escape_underscore_emphasis(text)
    text = text.replace("%%", "\\%\\%")
    if tags:
        text = text.replace("#", "\\#")
    return text


def _code_span(value: str) -> str:
    text = " ".join(value.split())
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    delimiter = "`" * (longest + 1)
    if text.startswith("`") or text.endswith("`"):
        text = f" {text} "
    return f"{delimiter}{text}{delimiter}"


def _heading(value: str) -> str:
    return _escape_inline(" ".join(value.split()))


def _cell(value: str | None) -> str:
    if value is None:
        return "-"
    return _escape_inline(" ".join(value.split())).replace("|", "\\|") or "-"


def _hyperlink(value: str) -> str:
    """Render one imported link so Obsidian makes it clickable.

    The escaped-text form kept the URL readable but dead: Obsidian only renders a
    link when it is an autolink (``<https://…>``) or a Markdown link. URLs with
    whitespace or angle brackets cannot be autolinks, so those keep the escaped
    text form instead of producing broken markup.
    """
    url = value.strip()
    if not url or _AUTOLINK_UNSAFE.search(url):
        return _escape_inline(url, tags=False)
    return f"<{url}>"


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
        warnings: list[str] = list(document.warnings)
        stem = Path(source_name).stem or "未命名"
        lines: list[str] = self._front_matter(document, source_name)

        lines.extend([f"# {_heading(stem)}", ""])
        lines.append(
            f"> 由 xmind2obsidian 从 {_code_span(source_name)} 转换生成，请勿直接反写原文件。"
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

        if warnings:
            lines.extend(["## 转换警告", ""])
            for warning in dict.fromkeys(warnings):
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
            if graph.fallback:
                lines.extend(self._fallback_block(sheet, graph))
                continue
            lines.extend(["```mermaid", self.renderer.render(graph), "```", ""])

        lines.extend(["### 转换信息", ""])
        lines.append(f"- 原始文件：{_code_span(source_name)}")
        lines.append(f"- Sheet：{_code_span(' '.join(sheet.title.split()))}（{source_format}）")
        lines.append(f"- 节点数量：{sheet.node_count}")
        graph_nodes = sum(len(graph.nodes) for graph in graphs)
        merged = {merged_id for graph in graphs for merged_id in graph.merged_ids}
        if merged:
            lines.append(f"- 图中节点：{graph_nodes}（{len(merged)} 个条件标签已并入边标签）")
        lines.append(f"- 关联关系：{sheet.relationship_count}")
        lines.append(f"- 转换模式：{self.options.mode}")
        if split:
            lines.append(f"- 图表分块：{len(graphs)}（按分支递归拆分）")
        degraded = [graph for graph in graphs if graph.fallback]
        if degraded:
            lines.append(f"- 降级为列表的块：{len(degraded)}（超出 Mermaid 上限且无法继续拆分）")
        lines.append("")

        if self.options.include_id_map:
            lines.extend(self._id_map(sheet, graphs))
        lines.extend(self._merged_section(sheet, graphs))
        lines.extend(self._notes_section(sheet, graphs))
        lines.extend(self._extra_section(sheet, graphs))
        return lines

    # ------------------------------------------------------------- sub-sections
    @staticmethod
    def _fallback_block(sheet: Sheet, graph: Graph) -> list[str]:
        """Render an oversized block as a nested list so no content is lost.

        Mermaid refuses the whole code block once ``maxEdges`` (500) or
        ``maxTextSize`` (50000) is exceeded, so a diagram that cannot be split
        any further is written as an indented outline plus its relationships.
        """
        lines = [
            f"> 该块超出 Mermaid 渲染上限：{_escape_inline(graph.fallback_reason)}。"
            "已降级为嵌套列表，内容不丢失。",
            "",
        ]
        scope = graph.scope_ids
        in_block = [node for node in sheet.iter_nodes() if node.id in scope]
        if not in_block:
            return [*lines, ""]
        base = min(node.depth for node in in_block)
        for node in in_block:
            level = max(0, node.depth - base)
            indent = "  " * min(level, _MAX_LIST_INDENT)
            marker = f" 〔L{level + 1}〕" if level > _MAX_LIST_INDENT else ""
            title = _escape_inline(" ".join(node.title.split())) or "（无标题）"
            lines.append(f"{indent}- {title}{marker}")
        lines.append("")

        relations = [
            relationship
            for relationship in sheet.relationships
            if relationship.source_id in scope and relationship.target_id in scope
        ]
        if relations:
            lines.extend(["关联关系：", ""])
            for relationship in relations:
                source = sheet.nodes.get(relationship.source_id)
                target = sheet.nodes.get(relationship.target_id)
                if source is None or target is None:
                    continue
                source_title = _escape_inline(" ".join(source.title.split()))
                target_title = _escape_inline(" ".join(target.title.split()))
                label = _escape_inline(" ".join((relationship.title or "").split()))
                suffix = f"（{label}）" if label else ""
                lines.append(f"- {source_title} → {target_title}{suffix}")
            lines.append("")
        return lines

    def _id_map(self, sheet: Sheet, graphs: list[Graph]) -> list[str]:
        mapping: dict[str, list[tuple[str, str]]] = {}
        for graph in graphs:
            block = (graph.block_title or "-") + ("（列表）" if graph.fallback else "")
            for node in graph.nodes:
                mapping.setdefault(node.internal_id, []).append((block, node.id))

        split = len(graphs) > 1
        if split:
            lines = ["### 节点 ID 映射", "", "| 分块 | Mermaid ID | XMind ID | 节点类型 | 文本 |"]
            lines.append("|---|---|---|---|---|")
        else:
            lines = ["### 节点 ID 映射", "", "| Mermaid ID | XMind ID | 节点类型 | 文本 |"]
            lines.append("|---|---|---|---|")

        for node in sheet.iter_nodes():
            occurrences = mapping.get(node.id)
            if not occurrences:
                prefix = "| - | （条件标签）" if split else "| （条件标签）"
                lines.append(
                    f"{prefix} | {_cell(node.source_id)} | {node.node_type.value} "
                    f"| {_cell(node.title)} |"
                )
                continue
            for block, mermaid_id in occurrences:
                prefix = f"| {_cell(block)} | {mermaid_id}" if split else f"| {mermaid_id}"
                lines.append(
                    f"{prefix} | {_cell(node.source_id)} | {node.node_type.value} "
                    f"| {_cell(node.title)} |"
                )
        lines.append("")
        return lines

    @staticmethod
    def _merged_section(sheet: Sheet, graphs: list[Graph]) -> list[str]:
        """Keep notes/labels/markers/links of nodes merged into condition edges."""
        merged = {merged_id for graph in graphs for merged_id in graph.merged_ids}
        entries: list[str] = []
        for node in sheet.iter_nodes():
            if node.id not in merged:
                continue
            details: list[str] = []
            if node.notes:
                details.append("备注：" + _escape_note(node.notes).replace("\n", " "))
            if node.labels:
                details.append("标签：" + _escape_inline("、".join(node.labels)))
            if node.markers:
                details.append("标记：" + _escape_inline("、".join(node.markers)))
            if node.hyperlinks:
                details.append("链接：" + "、".join(_hyperlink(link) for link in node.hyperlinks))
            if details:
                entries.append(f"- **条件标签 · {_heading(node.title)}**：" + "；".join(details))
        if not entries:
            return []
        return ["### 条件标签信息", "", *entries, ""]

    @staticmethod
    def _notes_section(sheet: Sheet, graphs: list[Graph]) -> list[str]:
        ids: dict[str, list[str]] = {}
        for graph in graphs:
            for node in graph.nodes:
                ids.setdefault(node.internal_id, []).append(node.id)
        noted = [node for node in sheet.iter_nodes() if node.notes and node.id in ids]
        if not noted:
            return []

        lines = ["### 节点备注", ""]
        for node in noted:
            body = _escape_note(node.notes or "").replace("\n", "\n  ")
            mermaid_ids = "、".join(ids[node.id])
            lines.append(f"- **{mermaid_ids} · {_heading(node.title)}**：{body}")
        lines.append("")
        return lines

    @staticmethod
    def _extra_section(sheet: Sheet, graphs: list[Graph]) -> list[str]:
        ids: dict[str, list[str]] = {}
        for graph in graphs:
            for node in graph.nodes:
                ids.setdefault(node.internal_id, []).append(node.id)
        items: list[str] = []
        for node in sheet.iter_nodes():
            if node.id not in ids:
                continue
            details: list[str] = []
            if node.labels:
                details.append("标签：" + _escape_inline("、".join(node.labels)))
            if node.markers:
                details.append("标记：" + _escape_inline("、".join(node.markers)))
            if node.hyperlinks:
                details.append("链接：" + "、".join(_hyperlink(link) for link in node.hyperlinks))
            if details:
                mermaid_ids = "、".join(ids[node.id])
                items.append(f"- **{mermaid_ids} · {_heading(node.title)}**：" + "；".join(details))
        if not items:
            return []
        return ["### 节点附加信息", "", *items, ""]
