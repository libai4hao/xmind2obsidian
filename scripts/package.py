"""Create a clean source ZIP for distribution.

Unlike zipping the working directory in Explorer, this script excludes local
virtual environments, Git metadata, test caches, temporary samples and build
artifacts. It includes the current working-tree contents, including uncommitted
source edits, so it is useful before creating a release commit as well.
"""

from __future__ import annotations

import argparse
import stat
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_ROOT = ROOT.name
INCLUDED_DIRS = {".github", "configs", "docs", "examples", "scripts", "src", "tests"}
INCLUDED_ROOT_FILES = {
    ".gitattributes",
    ".gitignore",
    "CHANGELOG.md",
    "LICENSE",
    "README.md",
    "pyproject.toml",
}
EXCLUDED_PARTS = {
    ".git",
    ".venv",
    "venv",
    ".tmp",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "build",
    "dist",
    "htmlcov",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".whl", ".log", ".tmp", ".part"}
EXCLUDED_NAMES = {".coverage", "conversion-report.json"}


def _included(relative: Path, output_relative: Path | None) -> bool:
    parts = relative.parts
    if not parts or any(part in EXCLUDED_PARTS for part in parts):
        return False
    if output_relative is not None and relative == output_relative:
        return False
    if parts[0] not in INCLUDED_DIRS and not (len(parts) == 1 and parts[0] in INCLUDED_ROOT_FILES):
        return False
    if (
        relative.name in EXCLUDED_NAMES
        or relative.name.startswith(".coverage.")
        or relative.name in {".DS_Store", "Thumbs.db"}
        or relative.suffix.lower() in EXCLUDED_SUFFIXES
        or relative.name.endswith(".swp")
    ):
        return False
    # ``examples/output`` holds generated samples; keep only its README.
    return not (parts[:2] == ("examples", "output") and relative.name != "README.md")


def build_archive(output: Path) -> Path:
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        output_relative = output.relative_to(ROOT)
    except ValueError:
        output_relative = None

    files = sorted(
        (
            path
            for path in ROOT.rglob("*")
            if path.is_file()
            and not path.is_symlink()
            and _included(path.relative_to(ROOT), output_relative)
        ),
        key=lambda path: path.relative_to(ROOT).as_posix().casefold(),
    )
    if not files:
        raise RuntimeError("没有找到可打包的项目文件")

    temporary = output.with_suffix(output.suffix + ".tmp")
    if temporary.exists():
        temporary.unlink()

    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for path in files:
                relative = path.relative_to(ROOT).as_posix()
                info = ZipInfo(f"{ARCHIVE_ROOT}/{relative}", date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(
                    info,
                    path.read_bytes(),
                    compress_type=ZIP_DEFLATED,
                    compresslevel=9,
                )
        temporary.replace(output)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return output


def _use_resilient_streams() -> None:
    """Never crash on a console whose codepage cannot show the status lines.

    GitHub's Windows runners default to cp1252, so printing Chinese raised
    ``UnicodeEncodeError`` and failed the packaging test; replacing instead of
    raising keeps the script usable on legacy consoles while UTF-8 terminals see
    no difference.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except (OSError, ValueError):
            continue


def main(argv: list[str] | None = None) -> int:
    _use_resilient_streams()
    parser = argparse.ArgumentParser(description="打包干净的 xmind2obsidian 源码 ZIP")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "dist" / f"{ARCHIVE_ROOT}-source.zip",
        help="输出 ZIP 路径（默认 dist/xmind2obsidian-source.zip）",
    )
    args = parser.parse_args(argv)

    try:
        archive = build_archive(args.output)
    except (OSError, RuntimeError) as exc:
        print(f"打包失败：{exc}", file=sys.stderr)
        return 1

    print(f"源码包：{archive}")
    print(f"大小：{archive.stat().st_size / 1024 / 1024:.2f} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
