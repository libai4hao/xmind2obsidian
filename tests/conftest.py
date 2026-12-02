"""Shared pytest fixtures."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from xmind_fixtures import (
    PROJECT_RELATIONSHIPS,
    PROJECT_ROOT,
    pack_json_sample,
    write_legacy_xmind,
    write_realistic_zen_xmind,
    write_zen_xmind,
)

#: Point this at a folder of real ``.xmind`` exports to run the acceptance
#: tests in ``test_local_samples.py``. Kept in the environment on purpose: the
#: repository never carries samples or machine-specific absolute paths.
SAMPLES_ENV_VAR = "X2O_SAMPLE_DIR"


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


@pytest.fixture
def realistic_zen_file(tmp_path: Path) -> Path:
    """One file shaped like a real XMind 2020+ export (see ``xmind_fixtures``)."""
    return write_realistic_zen_xmind(tmp_path / "input" / "02_基础语法.xmind")


@pytest.fixture
def realistic_zen_dir(tmp_path: Path) -> Path:
    """Two real-shaped files whose sheets share a title, in sibling directories."""
    root = tmp_path / "input"
    write_realistic_zen_xmind(root / "第一章" / "02_基础语法.xmind")
    write_realistic_zen_xmind(root / "第二章" / "03_组件相关语法.xmind")
    return root


@pytest.fixture(scope="session")
def local_samples_dir() -> Path:
    """Real ``.xmind`` exports, only when ``X2O_SAMPLE_DIR`` is set."""
    raw = os.environ.get(SAMPLES_ENV_VAR, "").strip()
    if not raw:
        pytest.skip(f"未设置 {SAMPLES_ENV_VAR}，跳过真实样本验收测试")
    directory = Path(raw).expanduser()
    if not directory.is_dir():
        pytest.skip(f"{SAMPLES_ENV_VAR} 指向的目录不存在：{directory}")
    if not any(directory.rglob("*.xmind")):
        pytest.skip(f"{directory} 下没有 .xmind 文件")
    return directory


@pytest.fixture(scope="session")
def packaged_samples_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The committed ``tests/samples/*/content.json`` packed into ``.xmind`` files.

    Unlike :func:`local_samples_dir` this always runs, including in CI: the
    folders hold a real export's structure with every title replaced by
    ``主题 N`` (see ``scripts/make_ci_samples.py``).
    """
    source = Path(__file__).parent / "samples"
    out = tmp_path_factory.mktemp("packed-samples")
    for folder in sorted(path for path in source.iterdir() if (path / "content.json").is_file()):
        pack_json_sample(folder, out / f"{folder.name}.xmind")
    return out
