"""Generate the sample .xmind files used by ``examples/``.

The files are written as real ZIP containers (one XMind 8 layout, one Zen
layout) so they can be opened in XMind as well as converted by this tool.

Run from the repository root:

    python scripts/make_samples.py
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from xmind2obsidian.application import convert_directory  # noqa: E402
from xmind2obsidian.core.options import ConvertOptions  # noqa: E402

EXAMPLES = REPO_ROOT / "examples"
INPUT_DIR = EXAMPLES / "input"
OUTPUT_DIR = EXAMPLES / "output"
_FIXED_DATE = (1980, 1, 1, 0, 0, 0)


def _writestr(archive: zipfile.ZipFile, name: str, content: str) -> None:
    """Write deterministic ZIP entries so rebuilding samples does not dirty git."""
    info = zipfile.ZipInfo(name, date_time=_FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    archive.writestr(info, content)


def _xml(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _topic_xml(topic: dict, indent: int) -> list[str]:
    pad = "  " * indent
    lines = [f"{pad}<topic id=\"{topic['id']}\">", f"{pad}  <title>{_xml(topic['title'])}</title>"]
    if topic.get("notes"):
        lines.append(f"{pad}  <notes><plain>{_xml(topic['notes'])}</plain></notes>")
    children = topic.get("children") or []
    if children:
        lines.append(f"{pad}  <children>")
        lines.append(f'{pad}    <topics type="attached">')
        for child in children:
            lines.extend(_topic_xml(child, indent + 3))
        lines.append(f"{pad}    </topics>")
        lines.append(f"{pad}  </children>")
    lines.append(f"{pad}</topic>")
    return lines


def write_legacy(path: Path, sheet_title: str, root: dict, relationships: list[dict]) -> None:
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" version="2.0">',
        '  <sheet id="sheet-1">',
        f"    <title>{_xml(sheet_title)}</title>",
    ]
    lines.extend(_topic_xml(root, 2))
    if relationships:
        lines.append("    <relationships>")
        for index, relationship in enumerate(relationships, start=1):
            lines.append(
                f'      <relationship id="rel-{index}" end1="{relationship["source"]}" '
                f'end2="{relationship["target"]}"><title>{_xml(relationship["title"])}</title>'
                "</relationship>"
            )
        lines.append("    </relationships>")
    lines.extend(["  </sheet>", "</xmap-content>"])

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        _writestr(archive, "content.xml", "\n".join(lines))
        _writestr(
            archive,
            "meta.xml",
            '<meta xmlns="urn:xmind:xmap:xmlns:meta:2.0" version="2.0"/>',
        )
        _writestr(
            archive,
            "META-INF/manifest.xml",
            '<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">'
            '<file-entry full-path="content.xml" media-type="text/xml"/></manifest>',
        )


def _topic_json(topic: dict) -> dict:
    data: dict = {"id": topic["id"], "class": "topic", "title": topic["title"]}
    children = topic.get("children") or []
    if children:
        data["children"] = {"attached": [_topic_json(child) for child in children]}
    if topic.get("notes"):
        data["notes"] = {"plain": {"content": topic["notes"]}}
    return data


def write_zen(path: Path, sheet_title: str, root: dict, relationships: list[dict]) -> None:
    sheet = {
        "id": "sheet-1",
        "class": "sheet",
        "title": sheet_title,
        "rootTopic": _topic_json(root),
        "relationships": [
            {
                "id": f"rel-{index}",
                "class": "relationship",
                "end1Id": relationship["source"],
                "end2Id": relationship["target"],
                "title": relationship["title"],
            }
            for index, relationship in enumerate(relationships, start=1)
        ],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        _writestr(archive, "content.json", json.dumps([sheet], ensure_ascii=False))
        _writestr(
            archive,
            "metadata.json",
            json.dumps({"creator": {"name": "XMind", "version": "12.0.0"}}, ensure_ascii=False),
        )
        _writestr(archive, "manifest.json", json.dumps({"file-entries": {}}))


PLAN_TREE = {
    "id": "root-plan",
    "title": "项目规划",
    "notes": "示例：从需求到发布的主流程",
    "children": [
        {"id": "plan-1", "title": "需求分析"},
        {"id": "plan-2", "title": "技术设计"},
        {
            "id": "plan-3",
            "title": "是否通过评审？",
            "children": [
                {
                    "id": "plan-3-y",
                    "title": "是",
                    "children": [{"id": "plan-3-y-1", "title": "进入开发"}],
                },
                {
                    "id": "plan-3-n",
                    "title": "否",
                    "children": [{"id": "plan-3-n-1", "title": "返工修改"}],
                },
            ],
        },
        {"id": "plan-4", "title": "灰度发布"},
    ],
}

RELEASE_TREE = {
    "id": "root-release",
    "title": "发布流程",
    "children": [
        {"id": "release-1", "title": "构建产物"},
        {"id": "release-2", "title": "部署预发"},
        {"id": "release-3", "title": "验证通过？"},
        {"id": "release-4", "title": "全量发布"},
    ],
}


def main() -> int:
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_legacy(
        INPUT_DIR / "项目规划.xmind",
        "项目流程",
        PLAN_TREE,
        [{"source": "plan-1", "target": "plan-2", "title": "输出"}],
    )
    write_zen(INPUT_DIR / "发布流程.xmind", "发布", RELEASE_TREE, [])

    batch = convert_directory(
        INPUT_DIR,
        OUTPUT_DIR,
        ConvertOptions(mode="flow", overwrite=True),
    )
    print(
        f"生成完成：{batch.total_files} 个输入，成功 {batch.success_count}，失败 {batch.failed_count}"
    )
    for output in batch.outputs:
        print(f"  - {output}")
    return 0 if batch.failed_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
