"""XMind 8 reader (``content.xml`` inside the ZIP container)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ..core.errors import ParseError, UnsupportedFormatError
from ..core.models import SourceFormat
from .archive import inspect_archive, open_archive, read_entry
from .base import RawDocument, RawRelationship, RawSheet, RawTopic, XMindParserAdapter


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_elements(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if _local(child.tag) == name]


def _first_child(element: ET.Element, name: str) -> ET.Element | None:
    for child in element:
        if _local(child.tag) == name:
            return child
    return None


def _element_text(element: ET.Element | None) -> str | None:
    if element is None:
        return None
    text = "".join(element.itertext()).strip()
    return text or None


def _child_text(element: ET.Element, name: str) -> str | None:
    return _element_text(_first_child(element, name))


class XMindLegacyAdapter(XMindParserAdapter):
    name = "xmind8"

    def detect_format(self, file_path: Path) -> str | None:
        self.validate(file_path)
        info = inspect_archive(file_path)
        return SourceFormat.XMIND8.value if info.has_content_xml else None

    def parse(self, file_path: Path) -> RawDocument:
        self.validate(file_path)
        info = inspect_archive(file_path)
        if not info.has_content_xml:
            raise UnsupportedFormatError(f"{file_path.name} 缺少 content.xml，不是 XMind 8 文件")

        with open_archive(file_path) as zf:
            payload = read_entry(zf, "content.xml")

        upper = payload.upper()
        if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
            raise ParseError(
                f"{file_path.name} 的 content.xml 包含 DTD/实体声明，出于安全考虑拒绝解析"
            )

        try:
            root = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise ParseError(
                f"{file_path.name} 的 content.xml 无法解析，文件可能已损坏：{exc}"
            ) from exc

        warnings: list[str] = []
        ignored: dict[str, int] = {}

        sheets: list[RawSheet] = []
        sheet_elements = [child for child in root if _local(child.tag) == "sheet"]
        if not sheet_elements:
            raise ParseError(f"{file_path.name} 中没有 sheet 节点")

        for index, sheet_element in enumerate(sheet_elements, start=1):
            root_element = _first_child(sheet_element, "topic")
            if root_element is None:
                warnings.append(f"第 {index} 个 Sheet 没有根主题，已跳过")
                continue
            sheets.append(
                RawSheet(
                    title=_child_text(sheet_element, "title") or "",
                    root=self._parse_topic(root_element, ignored),
                    source_id=sheet_element.get("id"),
                    relationships=self._parse_relationships(sheet_element, warnings),
                )
            )

        if not sheets:
            raise ParseError(f"{file_path.name} 中没有可转换的 Sheet")

        for kind, count in sorted(ignored.items()):
            warnings.append(f"已忽略 {count} 个 {kind} 项（不参与流程图）")

        return RawDocument(
            source_path=str(file_path),
            source_format=SourceFormat.XMIND8.value,
            sheets=sheets,
            warnings=warnings,
        )

    # ----------------------------------------------------------------- topics
    def _parse_topic(self, element: ET.Element, ignored: dict[str, int]) -> RawTopic:
        topic = RawTopic(
            title=_child_text(element, "title") or "",
            source_id=element.get("id"),
            notes=self._parse_notes(element),
            labels=self._parse_labels(element),
            markers=self._parse_markers(element),
            hyperlinks=self._parse_hyperlinks(element),
        )

        children_element = _first_child(element, "children")
        if children_element is None:
            return topic

        for special in ("summary", "boundary"):
            count = len(_child_elements(children_element, special)) + len(
                _child_elements(element, special)
            )
            if count:
                ignored[special] = ignored.get(special, 0) + count

        for topics_element in _child_elements(children_element, "topics"):
            group = (topics_element.get("type") or "attached").strip().lower()
            for child_element in _child_elements(topics_element, "topic"):
                if group == "attached":
                    topic.children.append(self._parse_topic(child_element, ignored))
                else:
                    ignored[group] = ignored.get(group, 0) + 1
        return topic

    @staticmethod
    def _parse_notes(element: ET.Element) -> str | None:
        notes = _first_child(element, "notes")
        if notes is None:
            return None
        plain = _element_text(_first_child(notes, "plain"))
        if plain:
            return plain
        return _element_text(_first_child(notes, "html"))

    @staticmethod
    def _parse_labels(element: ET.Element) -> list[str]:
        labels_element = _first_child(element, "labels")
        if labels_element is None:
            return []
        return [
            text
            for text in (_element_text(label) for label in _child_elements(labels_element, "label"))
            if text
        ]

    @staticmethod
    def _parse_markers(element: ET.Element) -> list[str]:
        refs = _first_child(element, "marker-refs")
        if refs is None:
            return []
        markers = [
            (ref.get("marker-id") or "").strip() for ref in _child_elements(refs, "marker-ref")
        ]
        return [marker for marker in markers if marker]

    @staticmethod
    def _parse_hyperlinks(element: ET.Element) -> list[str]:
        links: list[str] = []
        href = (element.get("href") or "").strip()
        if href:
            links.append(href)
        extensions = _first_child(element, "extensions")
        if extensions is not None:
            for extension in _child_elements(extensions, "extension"):
                provider = (extension.get("provider") or "").lower()
                if "hyperlink" not in provider:
                    continue
                content = _element_text(_first_child(extension, "content"))
                if content and content not in links:
                    links.append(content)
        return links

    @staticmethod
    def _parse_relationships(
        sheet_element: ET.Element, warnings: list[str]
    ) -> list[RawRelationship]:
        container = _first_child(sheet_element, "relationships")
        if container is None:
            return []
        relationships: list[RawRelationship] = []
        for element in _child_elements(container, "relationship"):
            source = (element.get("end1") or element.get("end-1") or "").strip()
            target = (element.get("end2") or element.get("end-2") or "").strip()
            if not source or not target:
                warnings.append("忽略一条缺少端点的关联关系")
                continue
            relationships.append(
                RawRelationship(
                    source_id=source,
                    target_id=target,
                    title=_child_text(element, "title"),
                )
            )
        return relationships
