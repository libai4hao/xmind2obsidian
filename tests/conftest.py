"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from xmind_fixtures import PROJECT_RELATIONSHIPS, PROJECT_ROOT, write_legacy_xmind, write_zen_xmind


@pytest.fixture
def legacy_file(tmp_path: Path) -> Path:
    return write_legacy_xmind(
        tmp_path / "项目规划.xmind",
        [
            {
                "id": "s1",
                "title": "项目流程",
                "root": PROJECT_ROOT,
                "relationships": PROJECT_RELATIONSHIPS,
            }
        ],
    )


@pytest.fixture
def zen_file(tmp_path: Path) -> Path:
    return write_zen_xmind(
        tmp_path / "项目流程.xmind",
        [
            {
                "id": "s1",
                "title": "项目流程",
                "root": PROJECT_ROOT,
                "relationships": PROJECT_RELATIONSHIPS,
            }
        ],
    )


@pytest.fixture
def multi_sheet_legacy(tmp_path: Path) -> Path:
    second_root = {
        "id": "root-2",
        "title": "网络配置",
        "children": [
            {"id": "n-1", "title": "Clash 安装"},
            {"id": "n-2", "title": "分流规则"},
        ],
    }
    return write_legacy_xmind(
        tmp_path / "多Sheet.xmind",
        [
            {"id": "s1", "title": "项目流程", "root": PROJECT_ROOT},
            {"id": "s2", "title": "网络配置", "root": second_root},
        ],
    )
