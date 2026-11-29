"""Documentation examples must match what the converter actually produces."""

from __future__ import annotations

import re
from pathlib import Path

from xmind2obsidian import ConvertOptions, convert_file

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"


def test_readme_output_sample_matches_conversion(tmp_path: Path) -> None:
    text = README.read_text(encoding="utf-8")
    match = re.search(r"````markdown\n(.*?)\n````", text, re.S)
    assert match, "README 输出示例块缺失"

    result = convert_file(
        REPO_ROOT / "examples" / "input" / "项目规划.xmind",
        tmp_path,
        ConvertOptions(mode="tree", split_sheets=False, output_format="md", overwrite=True),
    )

    assert result.status == "success"
    generated = (tmp_path / "项目规划.md").read_text(encoding="utf-8").rstrip("\n")
    assert match.group(1).rstrip("\n") == generated
