"""Turn raw parser output into the unified IR.

This is the only place that invents ids, resolves parents and matches
relationship endpoints, so every adapter stays dumb and every exporter sees
one consistent structure.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .errors import ParseError
from .models import Relationship, Sheet, SourceFormat, TopicNode, XMindDocument
from .options import DEFAULT_EMPTY_TITLE
from .rule_engine import RuleEngine

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..adapters.base import RawDocument, RawSheet, RawTopic


_INVISIBLE_CONTROLS = re.compile(r"[\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = _INVISIBLE_CONTROLS.sub("", value)
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return text or None


def _clean_list(values: list[str] | None) -> list[str]:
    cleaned: list[str] = []
    for value in values or []:
        text = _clean_text(str(value))
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


class Normalizer:
    """RawDocument -> XMindDocument."""

    def __init__(
        self,
        *,
        rules: RuleEngine | None = None,
        empty_title_label: str = DEFAULT_EMPTY_TITLE,
    ) -> None:
        self.rules = rules or RuleEngine()
        self.empty_title_label = empty_title_label
        self._counter = 0

    def normalize(self, raw: RawDocument) -> XMindDocument:
        if not raw.sheets:
            raise ParseError("XMind 文件中没有任何 Sheet，无法转换")

        self._counter = 0
        document = XMindDocument(
            source_path=raw.source_path,
            source_format=SourceFormat(raw.source_format),
            sheets=[],
            warnings=list(raw.warnings),
        )

        for sheet_index, raw_sheet in enumerate(raw.sheets, start=1):
            document.sheets.append(self._normalize_sheet(raw_sheet, sheet_index))

        return document

    def _normalize_sheet(self, raw_sheet: RawSheet, sheet_index: int) -> Sheet:
        """Normalise one sheet; ids are document-wide so sheets never collide."""
        nodes: dict[str, TopicNode] = {}
        source_index: dict[str, str] = {}
        sheet_warnings: list[str] = []

        root_id: str | None = None
        stack: list[tuple[RawTopic, str | None, int]] = [(raw_sheet.root, None, 0)]
        while stack:
            raw_topic, parent_id, depth = stack.pop()
            self._counter += 1
            node_id = f"n{self._counter:04d}"

            raw_title = _clean_text(raw_topic.title)
            if raw_title:
                title = raw_title
            else:
                title = self.empty_title_label
                sheet_warnings.append(
                    f"节点 {raw_topic.source_id or node_id} 文本为空，已使用占位文本"
                )

            source_id = _clean_text(raw_topic.source_id)
            if source_id:
                if source_id in source_index:
                    sheet_warnings.append(f"检测到重复的 XMind 节点 ID：{source_id}")
                else:
                    source_index[source_id] = node_id

            markers = _clean_list(raw_topic.markers)
            node = TopicNode(
                id=node_id,
                title=title,
                source_id=source_id,
                parent_id=parent_id,
                notes=_clean_text(raw_topic.notes),
                labels=_clean_list(raw_topic.labels),
                markers=markers,
                hyperlinks=_clean_list(raw_topic.hyperlinks),
                depth=depth,
                node_type=self.rules.classify(title, is_root=parent_id is None, markers=markers),
            )
            nodes[node_id] = node
            if parent_id is None:
                root_id = node_id
            else:
                nodes[parent_id].children.append(node_id)

            # Reversed push keeps the original pre-order / child order.
            for child_raw in reversed(raw_topic.children):
                stack.append((child_raw, node_id, depth + 1))

        if root_id is None:  # pragma: no cover - RawSheet always has a root
            raise ValueError("Sheet 没有根主题")

        raw_sheet_title = _clean_text(raw_sheet.title)
        sheet_title = raw_sheet_title or f"Sheet {sheet_index}"
        if not raw_sheet_title:
            sheet_warnings.append(f"Sheet {sheet_index} 缺少标题，已使用默认标题")

        relationships: list[Relationship] = []
        for rel_index, raw_rel in enumerate(raw_sheet.relationships, start=1):
            source = source_index.get(str(raw_rel.source_id))
            target = source_index.get(str(raw_rel.target_id))
            if not source or not target:
                sheet_warnings.append(
                    f"忽略关联关系：端点不存在（{raw_rel.source_id!r} → {raw_rel.target_id!r}）"
                )
                continue
            relationships.append(
                Relationship(
                    id=f"rel-{rel_index:04d}",
                    source_id=source,
                    target_id=target,
                    title=_clean_text(raw_rel.title),
                    relationship_type=raw_rel.relationship_type,
                    source_xmind_id=str(raw_rel.source_id),
                    target_xmind_id=str(raw_rel.target_id),
                )
            )

        return Sheet(
            id=f"sheet-{sheet_index:02d}",
            title=sheet_title,
            root_id=root_id,
            nodes=nodes,
            relationships=relationships,
            source_id=_clean_text(raw_sheet.source_id),
            warnings=sheet_warnings,
        )
