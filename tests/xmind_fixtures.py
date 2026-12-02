"""Builders for synthetic .xmind archives used by the test suite.

The fixtures are generated on the fly so the repository carries no opaque
binaries and every test states exactly which XMind structure it exercises.
"""

from __future__ import annotations

import json
import re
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
    # XMind 8 stores hyperlinks as ``xlink:href`` on the topic, never as a bare
    # ``href``. The fixture can produce both so a regression in either form is
    # caught.
    for link in topic.get("xlink_hyperlinks") or []:
        attrs += f' xlink:href="{_xml(link)}"'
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
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" version="2.0">',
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


def pack_json_sample(folder: Path, target: Path) -> Path:
    """Wrap a committed ``content.json`` folder back into an ``.xmind`` archive.

    ``tests/samples/*`` keeps only the JSON so the file is reviewable in a diff;
    packing happens at test time, which is why CI can run a real container
    without the repository carrying opaque binaries.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    metadata = {"creator": {"name": "XMind", "version": "12.0.0"}, "activeSheetId": "sample-sheet"}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", (folder / "content.json").read_bytes())
        archive.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False))
        archive.writestr("manifest.json", json.dumps({"file-entries": {}}))
    return target


# --------------------------------------------------------------------------
# "Real world" fixture: mirrors what actual XMind 2020+ exports look like
# --------------------------------------------------------------------------
#
# Files produced by the XMind desktop app carry a lot of noise that a minimal
# fixture never reproduces: ``theme`` / ``style`` / ``topicPositioning`` blocks,
# a topic-level ``extensions`` record, rich-text notes, markers, a summary and a
# boundary next to real children, and a *stub* ``content.xml`` kept for
# backwards compatibility. The tree below copies the shape of a real study map
# (six levels deep, ~50 topics, both 中文 and code-ish titles) so the suite sees
# the structure that broke earlier releases.

REALISTIC_SHEET_TITLE = "导图 1"

_STYLE = {"id": "style-1", "properties": {"fo:font-family": "NeverMind"}}
_THEME = {"id": "theme-1", "importantTheme": {"id": "theme-1", "map": {"id": "map-1"}}}


def _topic(
    source_id: str,
    title: str,
    children: list[dict] | None = None,
    *,
    markers: list[str] | None = None,
    notes: str | None = None,
    notes_html: str | None = None,
    labels: list[str] | None = None,
    href: str | None = None,
    summary: bool = False,
    boundary: bool = False,
) -> dict:
    """One topic in the exact key layout XMind writes."""
    data: dict = {"id": source_id, "class": "topic", "title": title, "style": _STYLE}
    if children:
        data["children"] = {"attached": children}
    if markers:
        data["markers"] = [{"markerId": marker} for marker in markers]
    if notes:
        data["notes"] = {"plain": {"content": notes}}
    elif notes_html:
        data["notes"] = {"html": {"content": notes_html}}
    if labels:
        data["labels"] = list(labels)
    if href:
        data["href"] = href
    # Summaries / boundaries live in the topic itself, never under ``children``.
    if summary:
        data["summaries"] = [
            {
                "id": f"{source_id}-summary",
                "range": "(0,1)",
                "topicId": f"{source_id}-child",
                "style": _STYLE,
            }
        ]
    if boundary:
        data["boundaries"] = [
            {"id": f"{source_id}-boundary", "range": "(0,1)", "title": "", "style": _STYLE}
        ]
    return data


def _realistic_root() -> dict:
    """A deep, wide tree shaped like a real study map."""
    return {
        "id": "root-basic",
        "class": "topic",
        "title": "基础语法",
        "structureClass": "org.xmind.ui.map.unbalanced",
        "style": _STYLE,
        "extensions": [
            {
                "content": [{"content": "3", "name": "right-number"}],
                "provider": "org.xmind.ui.map.unbalanced",
            }
        ],
        "children": {
            "attached": [
                _topic(
                    "t-app",
                    "创建应用",
                    [
                        _topic(
                            "t-app-1",
                            "Vue.createApp( )",
                            [
                                _topic(
                                    "t-app-1-1",
                                    "创建一个应用，任何的 Vue 相关内容，都应该在此部分编写。",
                                )
                            ],
                        ),
                        _topic(
                            "t-app-2",
                            "const vm = app.mount( )",
                            [
                                _topic(
                                    "t-app-2-1",
                                    "vm 就是获取应用的根组件，通过 vm 可以获取数据、属性和方法",
                                )
                            ],
                        ),
                        _topic("t-app-3", "vm.$data", [_topic("t-app-3-1", "获取数据对应内容")]),
                        _topic(
                            "t-app-4",
                            "data(){}",
                            [_topic("t-app-4-1", "data 方法，用于在 Vue 中声明数据")],
                        ),
                    ],
                    summary=True,
                    boundary=True,
                ),
                _topic(
                    "t-life",
                    "VUE 生命周期函数",
                    [
                        _topic(
                            "t-life-1",
                            "beforeCreate( )",
                            [_topic("t-life-1-1", "实例创建之前执行")],
                        ),
                        _topic(
                            "t-life-2", "Created( )", [_topic("t-life-2-1", "实例创建之后执行")]
                        ),
                        _topic(
                            "t-life-3",
                            "beforeMount( )",
                            [_topic("t-life-3-1", "渲染到页面之前执行")],
                        ),
                        _topic(
                            "t-life-4", "Mounted( )", [_topic("t-life-4-1", "渲染到页面之后执行")]
                        ),
                        _topic(
                            "t-life-5",
                            "beforeUpdate( )",
                            [_topic("t-life-5-1", "数据变化之前执行")],
                        ),
                        _topic(
                            "t-life-6", "updated( )", [_topic("t-life-6-1", "数据变化之后执行")]
                        ),
                    ],
                    markers=["symbol-attention"],
                    notes="在某一时刻会自动执行的函数（也叫钩子函数）",
                ),
                _topic(
                    "t-syntax",
                    "常用模板语法",
                    [
                        _topic(
                            "t-syntax-1",
                            "插值表达式{{xxx}}",
                            [
                                _topic(
                                    "t-syntax-1-1",
                                    "可以写 JavaScript 表达式，例如 {{1+2}}，但不能写语句。",
                                )
                            ],
                            markers=["star-red"],
                        ),
                        _topic(
                            "t-syntax-2",
                            "基础指令",
                            [
                                _topic(
                                    "t-syntax-2-1",
                                    "v-html",
                                    [
                                        _topic(
                                            "t-syntax-2-1-1",
                                            "转义输出变量的 HTML 标签",
                                            [
                                                _topic(
                                                    "t-syntax-2-1-1-1",
                                                    '示例：<span v-html="rawHtml"></span>',
                                                )
                                            ],
                                        )
                                    ],
                                ),
                                _topic(
                                    "t-syntax-2-2",
                                    "v-bind",
                                    [
                                        _topic(
                                            "t-syntax-2-2-1", '绑定属性值：<div :title="message">'
                                        )
                                    ],
                                ),
                                _topic(
                                    "t-syntax-2-3",
                                    "v-if",
                                    [
                                        _topic(
                                            "t-syntax-2-3-1",
                                            "值为 false 时直接移除 DOM 元素",
                                            markers=["c_symbol_heart"],
                                        )
                                    ],
                                ),
                            ],
                            href="https://cn.vuejs.org/guide/",
                        ),
                    ],
                ),
                _topic(
                    "t-style",
                    "样式绑定语法",
                    [
                        _topic(
                            "t-style-1",
                            "用字符串绑定动态样式",
                            [_topic("t-style-1-1", "在 data() 里定义变量")],
                        ),
                        _topic(
                            "t-style-2",
                            "用对象绑定动态样式",
                            [_topic("t-style-2-1", "classObject:{red:true}")],
                        ),
                    ],
                    labels=["样式", "重点"],
                ),
                _topic(
                    "t-loop",
                    "列表循环渲染",
                    [
                        _topic(
                            "t-loop-1",
                            "v-for",
                            [_topic("t-loop-1-1", "循环和判断不能写在一个标签上")],
                            markers=["symbol-attention"],
                        )
                    ],
                    notes_html="<p>渲染列表时使用 <b>v-for</b>，记得加 :key。</p>",
                ),
            ]
        },
    }


def count_topics(topic: dict) -> int:
    """Number of topics in one raw (JSON shaped) topic tree, iteratively."""
    total = 0
    stack = [topic]
    while stack:
        current = stack.pop()
        total += 1
        attached = (current.get("children") or {}).get("attached") or []
        stack.extend(child for child in attached if isinstance(child, dict))
    return total


def count_raw_topics(document) -> int:
    """Number of topics the parser returned, counted independently of the IR."""
    total = 0
    for sheet in document.sheets:
        stack = [sheet.root]
        while stack:
            current = stack.pop()
            total += 1
            stack.extend(current.children)
    return total


# --------------------------------------------------------------------------
# Reading a rendered Markdown file back
# --------------------------------------------------------------------------
#
# A node id is followed immediately by its opening shape character, and every
# shape Mermaid supports starts with a different one: ``[`` rectangle, ``(``
# rounded, ``{`` diamond, ``>`` asymmetric. Matching on ``[`` alone silently
# undercounts any map that contains a decision node, which is exactly what a
# real 33-topic export with one "……？" topic exposed.

_MERMAID_BLOCK = re.compile(r"```mermaid\n(.*?)```", re.S)
_MERMAID_NODE = re.compile(r"^ {4}(N\d+)(?=[\[\(\{>])", re.M)
# The map table has four columns for one block (``| N0001 | xmind | type | text |``)
# and five when the sheet was split (``| 块 | N0001 | xmind | type | text |``).
_MERMAID_MAP_ROW = re.compile(r"^\| (?:[^|\n]*\| )?(N\d{4}) \| ([^|\n]+?) \|", re.M)


def mermaid_blocks(text: str) -> list[str]:
    """Every ```` ```mermaid ```` body in a rendered document, in order."""
    return _MERMAID_BLOCK.findall(text)


def mermaid_node_ids(block: str) -> list[str]:
    """Node ids declared inside one Mermaid block, whatever their shape."""
    return _MERMAID_NODE.findall(block)


def mermaid_map_rows(text: str) -> list[tuple[str, str]]:
    """``(mermaid id, xmind id)`` pairs from the id-map table, both layouts."""
    rows = _MERMAID_MAP_ROW.findall(text)
    return [(mermaid_id, xmind_id.strip()) for mermaid_id, xmind_id in rows]


def _stub_content_xml(topic_count: int = 15) -> str:
    """The ``content.xml`` stub newer XMind leaves next to ``content.json``.

    It holds a *reduced* map, so a converter that wrongly prefers XML produces a
    very different node count — which is exactly what the regression test checks.
    """
    topics = "".join(
        f'<topic id="stub-{index}"><title>兼容占位 {index}</title></topic>'
        for index in range(1, topic_count + 1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" version="2.0">'
        '<sheet id="stub-sheet"><title>导图 1</title>'
        f'<topic id="stub-root"><title>基础语法</title><children><topics type="attached">'
        f"{topics}</topics></children></topic>"
        "</sheet></xmap-content>"
    )


def write_realistic_zen_xmind(
    path: Path,
    *,
    sheet_title: str = REALISTIC_SHEET_TITLE,
    include_stub_xml: bool = True,
    include_thumbnail: bool = True,
) -> Path:
    """Write one XMind 2020+ file that looks like a real app export."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet = {
        "id": "sheet-basic",
        "class": "sheet",
        "title": sheet_title,
        "rootTopic": _realistic_root(),
        "theme": _THEME,
        "topicPositioning": "fixed",
        "style": _STYLE,
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.json", json.dumps([sheet], ensure_ascii=False))
        if include_stub_xml:
            archive.writestr("content.xml", _stub_content_xml())
        # Real exports store an empty object here rather than a version string.
        archive.writestr("metadata.json", "{}")
        archive.writestr(
            "manifest.json",
            json.dumps({"file-entries": {"content.json": {}}}),
        )
        if include_thumbnail:
            archive.writestr("Thumbnails/thumbnail.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64)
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
