"""Regenerate ``tests/golden/legacy_sample.md``.

Run from the repository root::

    python tests/make_golden.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
sys.path[:0] = [str(REPO_ROOT / "src"), str(HERE)]

from xmind2obsidian.application import convert_file  # noqa: E402
from xmind2obsidian.core.options import ConvertOptions  # noqa: E402
from xmind_fixtures import PROJECT_RELATIONSHIPS, PROJECT_ROOT, write_legacy_xmind  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        source = write_legacy_xmind(
            root / "项目规划.xmind",
            [
                {
                    "id": "s1",
                    "title": "项目流程",
                    "root": PROJECT_ROOT,
                    "relationships": PROJECT_RELATIONSHIPS,
                }
            ],
        )
        result = convert_file(source, root / "out", ConvertOptions())
        if not result.success:
            print(f"生成失败：{result.error}")
            return 1
        target = HERE / "golden" / "legacy_sample.md"
        shutil.copy2(root / "out" / "项目规划.md", target)
        print(f"已更新：{target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
