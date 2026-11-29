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

from ..core.errors import ParseError, UnsupportedFormatError
from ..core.models import SourceFormat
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

        source_format = self.detect_format(file_path) or SourceFormat.XMIND_PARSER.value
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
                    root=self._parse_topic(root),
                    source_id=_text(sheet_data.get("id")),
                    relationships=self._parse_relationships(sheet_data),
                )
            )

        if not sheets:
            raise ParseError(f"{file_path.name} 中没有可转换的 Sheet")

        return RawDocument(
            source_path=str(file_path),
            source_format=source_format,
            sheets=sheets,
            warnings=["通过 xmindparser 解析：关系/备注等细节以其输出为准"],
        )

    def _parse_topic(self, data: dict[str, Any]) -> RawTopic:
        markers = data.get("makers") or data.get("markers") or []
        labels = data.get("labels") or []
        links: list[str] = []
        for key in ("hyperlink", "href"):
            value = _text(data.get(key))
            if value and value not in links:
                links.append(value)

        topic = RawTopic(
            title=_text(data.get("title")) or "",
            source_id=_text(data.get("id") or data.get("topicId")),
            notes=_text(data.get("note") or data.get("notes")),
            labels=[item for item in (_text(label) for label in labels) if item],
            markers=[item for item in (_text(marker) for marker in markers) if item],
            hyperlinks=links,
        )

        children = data.get("topic") or data.get("children") or []
        if isinstance(children, dict):
            children = children.get("attached") or []
        if isinstance(children, list):
            for child in children:
                if isinstance(child, dict):
                    topic.children.append(self._parse_topic(child))
        return topic

    @staticmethod
    def _parse_relationships(sheet_data: dict[str, Any]) -> list[RawRelationship]:
        raw = sheet_data.get("relationships")
        if not isinstance(raw, list):
            return []
        relationships: list[RawRelationship] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            source = _text(item.get("end1") or item.get("end1Id"))
            target = _text(item.get("end2") or item.get("end2Id"))
            if not source or not target:
                continue
            relationships.append(
                RawRelationship(
                    source_id=source,
                    target_id=target,
                    title=_text(item.get("title")),
                )
            )
        return relationships
