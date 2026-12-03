from __future__ import annotations

import os
import runpy
import subprocess
import sys
import zipfile
from pathlib import Path


def test_package_script_creates_clean_source_archive(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    archive_path = tmp_path / "release" / "source.zip"

    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "package.py"), "--output", str(archive_path)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert archive_path.is_file()

    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())

    assert "xmind2obsidian/README.md" in names
    assert "xmind2obsidian/pyproject.toml" in names
    assert "xmind2obsidian/scripts/package.py" in names
    assert "xmind2obsidian/src/xmind2obsidian/cli.py" in names
    assert "xmind2obsidian/tests/test_cli.py" in names
    assert not any("/.git/" in f"/{name}" for name in names)
    assert not any("/.venv/" in f"/{name}" for name in names)
    assert not any("/.tmp/" in f"/{name}" for name in names)
    assert not any("/__pycache__/" in f"/{name}" for name in names)
    assert not any(name.endswith((".pyc", ".whl", ".log")) for name in names)


def test_package_script_survives_a_legacy_console_codepage(tmp_path: Path) -> None:
    # The status lines are Chinese; a cp1252 console (GitHub's windows runner)
    # used to turn that into UnicodeEncodeError and a non-zero exit.
    root = Path(__file__).resolve().parents[1]
    archive_path = tmp_path / "legacy" / "source.zip"
    environment = {**os.environ, "PYTHONIOENCODING": "cp1252"}

    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "package.py"), "--output", str(archive_path)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )

    assert result.returncode == 0, result.stderr
    assert "UnicodeEncodeError" not in result.stderr
    assert archive_path.is_file()


def test_package_filter_excludes_local_and_generated_paths() -> None:
    root = Path(__file__).resolve().parents[1]
    namespace = runpy.run_path(str(root / "scripts" / "package.py"))
    included = namespace["_included"]

    for relative in (
        Path(".git/config"),
        Path(".venv/Scripts/python.exe"),
        Path(".tmp/probe.json"),
        Path("src/xmind2obsidian/__pycache__/cli.pyc"),
        Path("tests/.pytest_cache/v/cache/nodeids"),
        Path("dist/previous.zip"),
        Path("src/xmind2obsidian/module.pyc"),
    ):
        assert not included(relative, None), relative

    assert included(Path("src/xmind2obsidian/cli.py"), None)
    assert included(Path("tests/test_cli.py"), None)
