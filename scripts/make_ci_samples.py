"""Build the small, text-only CI samples from real XMind app exports.

The repository runs its test suite against synthetic fixtures, and
``tests/test_local_samples.py`` can only run where the real exports live. To
get a real *container* into CI without committing opaque binaries and without
publishing somebody's notes, this script keeps every structural detail of a real
export (``style`` / ``extensions`` / ``structureClass`` blocks, empty ``notes``
objects, markers, one summary, one boundary, the compatibility ``content.xml``
stub) and replaces every title with ``主题 N`` — a decision topic keeps its
trailing ``？`` so it still renders as a diamond.

Usage::

    python scripts/make_ci_samples.py --source <folder with real .xmind> \
        --out tests/samples --budget 60

The output is committed as plain ``content.json``; ``tests/conftest.py`` packs it
into an ``.xmind`` archive at test time, so a reviewer can read the diff and CI
still sees a file the app would accept.
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

#: (file name inside the source folder, output folder, node budget)
SAMPLE_PLAN = (
    ("java源代码.xmind", "zen-33-with-decision", 33),
    ("02_基础语法.xmind", "zen-60-with-marks", 60),
)


def _attached(topic: dict) -> list[dict]:
    return (topic.get("children") or {}).get("attached") or []


def _size(topic: dict) -> int:
    return 1 + sum(_size(child) for child in _attached(topic))


def _protected(topic: dict) -> bool:
    """Topics whose whole subtree must survive trimming (they carry metadata)."""
    if topic.get("markers") or topic.get("boundaries"):
        return True
    if (topic.get("children") or {}).get("summary"):
        return True
    notes = topic.get("notes") or {}
    return bool(notes)


def _trim(topic: dict, budget: int) -> dict:
    """Keep the root, every protected subtree, then fill up to ``budget``."""
    children = _attached(topic)
    picked: dict[int, dict] = {}
    rest = budget - 1

    for index, child in enumerate(children):
        if _protected(child) and _size(child) <= max(rest, 1):
            picked[index] = child
            rest -= _size(child)

    for index, child in enumerate(children):
        if index in picked or rest <= 0:
            continue
        if _size(child) <= rest:
            picked[index] = child
            rest -= _size(child)
        elif rest > 1:
            branch = _trim(child, rest)
            picked[index] = branch
            rest -= _size(branch)

    trimmed = dict(topic)
    trimmed["children"] = {**topic["children"], "attached": [picked[i] for i in sorted(picked)]}
    return trimmed


def _desensitize(topic: dict, counter: list[int]) -> dict:
    counter[0] += 1
    index = counter[0]
    title = topic.get("title") or ""
    topic["title"] = (
        f"分支问题 {index}？" if title.rstrip().endswith(("?", "？")) else f"主题 {index}"
    )
    for child in _attached(topic):
        _desensitize(child, counter)
    for group in ("summary", "detached"):
        for child in (topic.get("children") or {}).get(group) or []:
            _desensitize(child, counter)
    return topic


def _load_root(source: Path) -> dict:
    with zipfile.ZipFile(source) as archive:
        sheets = json.loads(archive.read("content.json"))
    return sheets[0]["rootTopic"]


def build(source_dir: Path, out_dir: Path, budget: int) -> list[Path]:
    written: list[Path] = []
    for name, folder, planned in SAMPLE_PLAN:
        candidates = list(source_dir.rglob(name))
        if not candidates:
            raise SystemExit(f"找不到样本：{source_dir} 下的 {name}")
        root = _load_root(candidates[0])
        limit = min(budget, planned)
        if _size(root) > limit:
            root = _trim(root, limit)
        _desensitize(root, [0])
        sheet = [{"id": "sample-sheet", "class": "sheet", "title": "导图 1", "rootTopic": root}]

        target = out_dir / folder
        target.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(sheet, ensure_ascii=False, separators=(",", ":")) + "\n"
        (target / "content.json").write_text(payload, encoding="utf-8", newline="\n")
        written.append(target / "content.json")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="含真实 .xmind 的目录")
    parser.add_argument("--out", type=Path, default=Path("tests/samples"))
    parser.add_argument("--budget", type=int, default=60, help="每个样本保留的节点上限")
    args = parser.parse_args()

    for path in build(args.source, args.out, args.budget):
        print(f"{path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
