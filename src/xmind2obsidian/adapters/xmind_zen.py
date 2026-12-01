"""XMind Zen / 2020+ / 2026 reader (``content.json`` inside the ZIP container)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..core.errors import ParseError, UnsupportedFormatError
from .archive import inspect_archive, inspect_zip, open_archive, read_entry
from .base import RawDocument, RawRelationship, RawSheet, RawTopic, XMindParserAdapter
from .utils import html_to_text


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    text = value.strip()
    return text or None


class XMindZenAdapter(XMindParserAdapter):
    name = "xmind_zen"

    def detect_format(self, file_path: Path) -> str | None:
        self.validate(file_path)
        info = inspect_archive(file_path)
        if info.has_content_json:
            return info.source_format.value
        return None

    def parse(self, file_path: Path) -> RawDocument:
        self.validate(file_path)
        with open_archive(file_path) as zf:
            info = inspect_zip(zf, file_path)
            if not info.has_content_json:
                raise UnsupportedFormatError(
                    f"{file_path.name} 缺少 content.json，不是 Zen/2020+ 文件"
                )
            payload = read_entry(zf, "content.json")

        try:
            data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ParseError(
                f"{file_path.name} 的 content.json 不是有效 JSON，文件可能已加密或损坏：{exc}"
            ) from exc

        if isinstance(data, dict):
            data = data.get("sheets")
        if not isinstance(data, list) or not data:
            raise ParseError(f"{file_path.name} 中没有 Sheet 数据")

        warnings: list[str] = []
        ignored: dict[str, int] = {}
        sheets: list[RawSheet] = []

        for index, sheet_data in enumerate(data, start=1):
            if not isinstance(sheet_data, dict):
                warnings.append(f"第 {index} 个 Sheet 结构异常，已跳过")
                continue
            root_data = sheet_data.get("rootTopic")
            if not isinstance(root_data, dict):
                warnings.append(f"第 {index} 个 Sheet 缺少根主题，已跳过")
                continue
            sheets.append(
                RawSheet(
                    title=_as_text(sheet_data.get("title")) or "",
                    root=self._parse_topic(root_data, ignored),
                    source_id=_as_text(sheet_data.get("id")),
                    relationships=self._parse_relationships(sheet_data, ignored),
                )
            )

        if not sheets:
            raise ParseError(f"{file_path.name} 中没有可转换的 Sheet")

        for kind, count in sorted(ignored.items()):
            warnings.append(f"已忽略 {count} 个 {kind} 项（不参与流程图）")

        return RawDocument(
            source_path=str(file_path),
            source_format=info.source_format.value,
            sheets=sheets,
            warnings=warnings,
        )

    # ----------------------------------------------------------------- topics
    def _parse_topic(self, data: dict[str, Any], ignored: dict[str, int]) -> RawTopic:
        """Build a topic tree without Python recursion (deep maps stay flat)."""
        topic, summary_marks = self._topic_fields(data, ignored)
        stack: list[tuple[dict[str, Any], RawTopic, int]] = [(data, topic, summary_marks)]
        while stack:
            current_data, parent, current_summaries = stack.pop()
            children = current_data.get("children")
            if not isinstance(children, dict):
                continue
            pending: list[tuple[dict[str, Any], RawTopic, int]] = []
            attached = children.get("attached")
            if isinstance(attached, list):
                for child in attached:
                    if isinstance(child, dict):
                        child_topic, child_summaries = self._topic_fields(child, ignored)
                        parent.children.append(child_topic)
                        pending.append((child, child_topic, child_summaries))
                    else:
                        ignored["异常结构"] = ignored.get("异常结构", 0) + 1
            detached = children.get("detached")
            if isinstance(detached, list):
                ignored["detached"] = ignored.get("detached", 0) + len(detached)
            summary_group = children.get("summary")
            if isinstance(summary_group, list) and not current_summaries:
                # XMind writes the summary topic under ``children.summary`` and the
                # summary range under the topic-level ``summaries`` array. The range
                # array is authoritative (see the XMind 8 reader), so the topic group
                # is only counted when the array is missing — otherwise one summary
                # would be counted twice.
                ignored["summary"] = ignored.get("summary", 0) + len(summary_group)
            stack.extend(reversed(pending))
        return topic

    def _topic_fields(self, data: dict[str, Any], ignored: dict[str, int]) -> tuple[RawTopic, int]:
        raw_labels = data.get("labels")
        labels: list[str] = []
        if raw_labels is not None:
            if isinstance(raw_labels, list):
                for item in raw_labels:
                    if isinstance(item, str):
                        label = _as_text(item)
                        if label:
                            labels.append(label)
                    else:
                        ignored["异常 labels"] = ignored.get("异常 labels", 0) + 1
            else:
                ignored["异常 labels"] = ignored.get("异常 labels", 0) + 1
        topic = RawTopic(
            title=_as_text(data.get("title")) or "",
            source_id=_as_text(data.get("id")),
            notes=self._parse_notes(data.get("notes")),
            labels=labels,
            markers=self._parse_markers(data.get("markers")),
            hyperlinks=self._parse_hyperlinks(data),
        )

        # Boundaries are a topic-level list in content.json (not under "children"),
        # so they are counted even when the topic has no children at all.
        boundaries = data.get("boundaries")
        if isinstance(boundaries, list) and boundaries:
            ignored["boundary"] = ignored.get("boundary", 0) + len(boundaries)

        # Same for summaries: real XMind 2020+ exports keep the range array on the
        # topic itself, next to (not inside) ``children.summary``.
        summaries = data.get("summaries")
        summary_marks = 0
        if isinstance(summaries, list) and summaries:
            summary_marks = len(summaries)
            ignored["summary"] = ignored.get("summary", 0) + summary_marks
        return topic, summary_marks

    @staticmethod
    def _parse_notes(value: Any) -> str | None:
        if isinstance(value, str):
            return _as_text(value)
        if not isinstance(value, dict):
            return None
        plain = value.get("plain")
        if isinstance(plain, dict):
            text = _as_text(plain.get("content"))
            if text:
                return text
        elif isinstance(plain, str):
            text = _as_text(plain)
            if text:
                return text
        rich = value.get("html") or value.get("realHTML")
        if isinstance(rich, dict):
            return html_to_text(_as_text(rich.get("content")))
        if isinstance(rich, str):
            return html_to_text(rich)
        return None

    @staticmethod
    def _parse_markers(value: Any) -> list[str]:
        markers: list[str] = []
        if not isinstance(value, list):
            return markers
        for item in value:
            if isinstance(item, dict):
                marker_id = _as_text(item.get("markerId") or item.get("marker-id"))
            else:
                marker_id = _as_text(item)
            if marker_id and marker_id not in markers:
                markers.append(marker_id)
        return markers

    @staticmethod
    def _parse_hyperlinks(data: dict[str, Any]) -> list[str]:
        links: list[str] = []
        href = _as_text(data.get("href"))
        if href:
            links.append(href)
        hyperlink = data.get("hyperlink")
        if isinstance(hyperlink, dict):
            url = _as_text(hyperlink.get("url"))
            if url and url not in links:
                links.append(url)
        return links

    def _parse_relationships(
        self,
        sheet_data: dict[str, Any],
        ignored: dict[str, int],
    ) -> list[RawRelationship]:
        raw = sheet_data.get("relationships")
        if raw is None:
            return []
        if not isinstance(raw, list):
            ignored["异常关系结构"] = ignored.get("异常关系结构", 0) + 1
            return []
        relationships: list[RawRelationship] = []
        for item in raw:
            if not isinstance(item, dict):
                ignored["异常关系结构"] = ignored.get("异常关系结构", 0) + 1
                continue
            source = _as_text(item.get("end1Id") or item.get("end1"))
            target = _as_text(item.get("end2Id") or item.get("end2"))
            if not source or not target:
                ignored["缺少端点的关系"] = ignored.get("缺少端点的关系", 0) + 1
                continue
            relationships.append(
                RawRelationship(
                    source_id=source,
                    target_id=target,
                    title=_as_text(item.get("title")),
                )
            )
        return relationships


__all__ = ["XMindZenAdapter"]
