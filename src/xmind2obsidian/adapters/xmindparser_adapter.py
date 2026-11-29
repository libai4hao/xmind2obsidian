"""Optional adapter backed by the third-party ``xmindparser`` library.

The built-in readers are the default because they are dependency-free and give
full control over ids / notes / relationships. This adapter exists for users who
already have ``xmindparser`` installed and want a second opinion on tricky files
(``--backend xmindparser``, or the automatic fallback).
"""

from __future__ import annotations

import importlib.util
from contextlib import suppress
from pathlib import Path
from typing import Any

from ..core.errors import ParseError, UnsafeContentError, UnsupportedFormatError
from .archive import ArchiveInfo
from .base import RawDocument, RawRelationship, RawSheet, RawTopic, XMindParserAdapter


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        value = " ".join(str(item) for item in value)
    text = str(value).strip()
    return text or None


class XMindParserLibAdapter(XMindParserAdapter):
    name = "xmindparser"

    @staticmethod
    def available() -> bool:
        return importlib.util.find_spec("xmindparser") is not None

    @staticmethod
    def _preflight(file_path: Path) -> ArchiveInfo:
        from .archive import inspect_archive, open_archive, read_entry, validate_entry
        from .xmind_legacy import contains_doctype

        info = inspect_archive(file_path)
        with open_archive(file_path) as zf:
            if info.has_content_json:
                validate_entry(zf, "content.json")
            if info.has_content_xml:
                payload = read_entry(zf, "content.xml")
                if contains_doctype(payload):
                    raise UnsafeContentError(
                        f"{file_path.name} 的 content.xml 包含 DTD/实体声明，"
                        "出于安全考虑拒绝交给第三方解析器"
                    )
        return info

    def detect_format(self, file_path: Path) -> str | None:
        try:
            from .archive import inspect_archive

            return inspect_archive(file_path).source_format.value
        except Exception:
            return None

    def parse(self, file_path: Path) -> RawDocument:
        self.validate(file_path)
        if not self.available():
            raise UnsupportedFormatError("后端 xmindparser 未安装，请执行：pip install xmindparser")
        info = self._preflight(file_path)

        import xmindparser  # noqa: PLC0415  (optional dependency, imported lazily)

        config = getattr(xmindparser, "config", None)
        if config is not None:
            for key in ("showTopicId", "showStructure", "showRelationship"):
                with suppress(KeyError, TypeError):
                    config[key] = True

        try:
            data = xmindparser.xmind_to_dict(str(file_path))
        except Exception as exc:  # third-party library raises bare exceptions
            raise ParseError(f"xmindparser 解析失败：{exc}") from exc

        if not isinstance(data, list) or not data:
            raise ParseError(f"{file_path.name} 中没有可转换的 Sheet")

        source_format = info.source_format
        ignored: dict[str, int] = {}
        sheets: list[RawSheet] = []
        for sheet_data in data:
            if not isinstance(sheet_data, dict):
                continue
            root = sheet_data.get("topic")
            if not isinstance(root, dict):
                continue
            sheets.append(
                RawSheet(
                    title=_text(sheet_data.get("title")) or "",
                    root=self._parse_topic(root, ignored),
                    source_id=_text(sheet_data.get("id")),
                    relationships=self._parse_relationships(sheet_data, ignored),
                )
            )

        if not sheets:
            raise ParseError(f"{file_path.name} 中没有可转换的 Sheet")

        warnings = ["通过 xmindparser 解析：关系/备注等细节以其输出为准"]
        for kind, count in sorted(ignored.items()):
            warnings.append(f"已忽略 {count} 个 {kind} 项（不参与流程图）")

        return RawDocument(
            source_path=str(file_path),
            source_format=source_format,
            sheets=sheets,
            warnings=warnings,
        )

    def _parse_topic(self, data: dict[str, Any], ignored: dict[str, int]) -> RawTopic:
        """Build a topic tree without Python recursion (deep maps stay flat)."""
        topic = self._topic_fields(data, ignored)
        stack: list[tuple[dict[str, Any], RawTopic]] = [(data, topic)]
        while stack:
            current_data, parent = stack.pop()
            self._count_ignored(current_data, ignored)
            children = (
                current_data.get("topics")
                or current_data.get("topic")
                or current_data.get("children")
                or []
            )
            attached = (children.get("attached") or []) if isinstance(children, dict) else children
            pending: list[tuple[dict[str, Any], RawTopic]] = []
            if isinstance(attached, list):
                for child in attached:
                    if isinstance(child, dict):
                        child_topic = self._topic_fields(child, ignored)
                        parent.children.append(child_topic)
                        pending.append((child, child_topic))
                    else:
                        ignored["异常结构"] = ignored.get("异常结构", 0) + 1
            stack.extend(reversed(pending))
        return topic

    @staticmethod
    def _count_ignored(data: dict[str, Any], ignored: dict[str, int]) -> None:
        for key, label in (("boundaries", "boundary"), ("summaries", "summary")):
            value = data.get(key)
            if isinstance(value, list) and value:
                ignored[label] = ignored.get(label, 0) + len(value)
        children = data.get("children")
        if isinstance(children, dict):
            for key in ("detached", "summary"):
                value = children.get(key)
                if isinstance(value, list) and value:
                    ignored[key] = ignored.get(key, 0) + len(value)

    def _topic_fields(self, data: dict[str, Any], ignored: dict[str, int]) -> RawTopic:
        markers = data.get("makers") or data.get("markers") or []
        raw_labels = data.get("labels")
        labels: list[str] = []
        if raw_labels is not None:
            if isinstance(raw_labels, list):
                for item in raw_labels:
                    if isinstance(item, str):
                        label = _text(item)
                        if label:
                            labels.append(label)
                    else:
                        ignored["异常 labels"] = ignored.get("异常 labels", 0) + 1
            else:
                ignored["异常 labels"] = ignored.get("异常 labels", 0) + 1
        links: list[str] = []
        for key in ("hyperlink", "href"):
            value = _text(data.get(key))
            if value and value not in links:
                links.append(value)

        return RawTopic(
            title=_text(data.get("title")) or "",
            source_id=_text(data.get("id") or data.get("topicId")),
            notes=_text(data.get("note") or data.get("notes")),
            labels=labels,
            markers=self._marker_ids(markers),
            hyperlinks=links,
        )

    @staticmethod
    def _marker_ids(markers: Any) -> list[str]:
        result: list[str] = []
        if not isinstance(markers, list):
            return result
        for item in markers:
            if isinstance(item, dict):
                marker = _text(item.get("markerId") or item.get("marker-id"))
            else:
                marker = _text(item)
            if marker and marker not in result:
                result.append(marker)
        return result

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
            source = _text(item.get("end1") or item.get("end1Id"))
            target = _text(item.get("end2") or item.get("end2Id"))
            if not source or not target:
                ignored["缺少端点的关系"] = ignored.get("缺少端点的关系", 0) + 1
                continue
            relationships.append(
                RawRelationship(
                    source_id=source,
                    target_id=target,
                    title=_text(item.get("title")),
                )
            )
        return relationships
