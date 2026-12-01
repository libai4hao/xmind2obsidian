"""XMind 8 reader (``content.xml`` inside the ZIP container)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from xml.parsers import expat

from ..core.errors import ParseError, UnsafeContentError, UnsupportedFormatError
from ..core.models import SourceFormat
from .archive import inspect_archive, inspect_zip, open_archive, read_entry
from .base import RawDocument, RawRelationship, RawSheet, RawTopic, XMindParserAdapter
from .utils import html_to_text


class _DoctypeFound(Exception):
    """Raised from the expat callback as soon as a DOCTYPE declaration is seen."""


def contains_doctype(payload: bytes) -> bool:
    """True when the XML declares a DOCTYPE (and therefore can declare entities).

    A byte search for ``<!DOCTYPE`` is not enough: in UTF-16 the bytes are
    interleaved with NULs, so the check would be skipped while expat still
    expands the entities. Letting expat itself report the declaration is
    independent of the document encoding, and it no longer false-positives on
    text such as ``<![CDATA[<!DOCTYPE html>]]>``. Malformed XML is left to the
    real parse below.
    """
    parser = expat.ParserCreate()

    def _on_doctype(*_args: object) -> None:
        raise _DoctypeFound

    parser.StartDoctypeDeclHandler = _on_doctype
    try:
        parser.Parse(payload, True)
    except _DoctypeFound:
        return True
    except expat.ExpatError:
        return False
    return False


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
        is_legacy = info.has_content_xml and not info.has_content_json
        return SourceFormat.XMIND8.value if is_legacy else None

    def parse(self, file_path: Path) -> RawDocument:
        self.validate(file_path)
        with open_archive(file_path) as zf:
            info = inspect_zip(zf, file_path)
            if not info.has_content_xml:
                raise UnsupportedFormatError(
                    f"{file_path.name} 缺少 content.xml，不是 XMind 8 文件"
                )
            payload = read_entry(zf, "content.xml")

        if contains_doctype(payload):
            raise UnsafeContentError(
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
        """Build a topic tree without Python recursion (deep maps stay flat)."""
        topic, marker_count, children_element = self._topic_fields(element, ignored)
        stack: list[tuple[RawTopic, int, ET.Element | None]] = [
            (topic, marker_count, children_element)
        ]
        while stack:
            parent, current_markers, children = stack.pop()
            if children is None:
                continue
            pending: list[tuple[RawTopic, int, ET.Element | None]] = []
            for topics_element in _child_elements(children, "topics"):
                group = (topics_element.get("type") or "attached").strip().lower()
                for child_element in _child_elements(topics_element, "topic"):
                    if group == "attached":
                        child, child_markers, child_children = self._topic_fields(
                            child_element, ignored
                        )
                        parent.children.append(child)
                        pending.append((child, child_markers, child_children))
                    elif group == "summary" and current_markers:
                        # Already counted through <summaries>; keep the topic out of the graph.
                        continue
                    else:
                        ignored[group] = ignored.get(group, 0) + 1
            stack.extend(reversed(pending))
        return topic

    def _topic_fields(
        self, element: ET.Element, ignored: dict[str, int]
    ) -> tuple[RawTopic, int, ET.Element | None]:
        """Parse one topic's own fields (no children) and count ignored ranges."""
        topic = RawTopic(
            title=_child_text(element, "title") or "",
            source_id=element.get("id"),
            notes=self._parse_notes(element),
            labels=self._parse_labels(element),
            markers=self._parse_markers(element),
            hyperlinks=self._parse_hyperlinks(element),
        )

        # XMind 8 keeps boundaries in <boundaries><boundary/></boundaries> directly
        # under the topic, so this has to run before the "no children" early return.
        children_element = _first_child(element, "children")
        boundaries = _first_child(element, "boundaries")
        boundary_count = len(_child_elements(element, "boundary"))
        if boundaries is not None:
            boundary_count += len(_child_elements(boundaries, "boundary"))
        if children_element is not None:
            boundary_count += len(_child_elements(children_element, "boundary"))
        if boundary_count:
            ignored["boundary"] = ignored.get("boundary", 0) + boundary_count

        # Summaries are declared twice: <summaries><summary/></summaries> marks the
        # range, and the summary topic itself sits under <topics type="summary">.
        # Count the marker container as authoritative so the two are not double
        # counted; fall back to the topic group when the container is missing.
        summaries = _first_child(element, "summaries")
        marker_count = len(_child_elements(summaries, "summary")) if summaries is not None else 0
        legacy_summaries = len(_child_elements(element, "summary"))
        if children_element is not None:
            legacy_summaries += len(_child_elements(children_element, "summary"))
        if marker_count:
            ignored["summary"] = ignored.get("summary", 0) + marker_count
        elif legacy_summaries:
            marker_count = legacy_summaries
            ignored["summary"] = ignored.get("summary", 0) + legacy_summaries

        return topic, marker_count, children_element

    @staticmethod
    def _parse_notes(element: ET.Element) -> str | None:
        notes = _first_child(element, "notes")
        if notes is None:
            return None
        plain = _element_text(_first_child(notes, "plain"))
        if plain:
            return plain
        # XMind 8 stores rich text HTML as an escaped string inside <html>, so
        # itertext alone would keep the tags; run the same best-effort cleanup
        # the Zen adapter uses.
        return html_to_text(_element_text(_first_child(notes, "html")))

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
        # XMind 8 writes the link as ``xlink:href``; ElementTree expands the
        # prefix into ``{http://www.w3.org/1999/xlink}href``. Reading only the
        # bare ``href`` attribute silently dropped every link of a real XMind 8
        # export, while the fixtures (which used the bare form) kept passing.
        for name, value in element.attrib.items():
            if name == "href" or not name.endswith("}href"):
                continue
            link = (value or "").strip()
            if link and link not in links:
                links.append(link)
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
