"""Archive inspection: format, encryption and entry availability.

XMind files are ZIP containers. Reading the central directory is enough to
classify them, so nothing is ever extracted to disk.
"""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

from ..core.errors import (
    CorruptedFileError,
    InputNotFoundError,
    InvalidInputError,
    UnsupportedFormatError,
)
from ..core.models import SourceFormat

MAX_ENTRY_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ArchiveInfo:
    path: str
    entries: tuple[str, ...]
    has_content_xml: bool
    has_content_json: bool
    has_manifest_xml: bool
    has_manifest_json: bool
    encrypted: bool
    source_format: SourceFormat


def open_archive(path: Path) -> zipfile.ZipFile:
    if not path.exists():
        raise InputNotFoundError(f"输入文件不存在：{path}")
    if not path.is_file():
        raise InvalidInputError(f"输入不是文件：{path}")
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise CorruptedFileError(f"不是有效的 XMind（ZIP）文件：{path.name}（{exc}）") from exc


def read_entry(zf: zipfile.ZipFile, name: str) -> bytes:
    try:
        info = zf.getinfo(name)
    except KeyError as exc:
        raise UnsupportedFormatError(f"XMind 包内缺少 {name}") from exc
    if info.file_size > MAX_ENTRY_BYTES:
        raise UnsupportedFormatError(f"XMind 包内 {name} 过大，拒绝解析")
    return zf.read(info)


def _load_json_bytes(data: bytes) -> dict | None:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def inspect_archive(path: Path) -> ArchiveInfo:
    if path.suffix.lower() != ".xmind":
        raise InvalidInputError(f"不是 .xmind 文件：{path}")
    with open_archive(path) as zf:
        entries = tuple(zf.namelist())
        names = set(entries)
        has_content_xml = "content.xml" in names
        has_content_json = "content.json" in names
        has_manifest_xml = "META-INF/manifest.xml" in names
        has_manifest_json = "manifest.json" in names

        encrypted = False
        if has_manifest_xml:
            try:
                manifest = zf.read("META-INF/manifest.xml").decode("utf-8", errors="ignore")
            except (OSError, KeyError):
                manifest = ""
            if "encryption" in manifest.lower():
                encrypted = True
        if has_manifest_json:
            manifest_json = _load_json_bytes(zf.read("manifest.json")) or {}
            if "encryption-data" in manifest_json or manifest_json.get("encrypted") is True:
                encrypted = True

        if not has_content_xml and not has_content_json:
            raise UnsupportedFormatError(
                f"{path.name} 不是可识别的 XMind 容器（缺少 content.xml / content.json）"
            )
        if encrypted:
            raise UnsupportedFormatError(
                f"{path.name} 已加密（XMind 密码保护），本工具无法读取，请先在 XMind 中导出"
            )

        source_format = SourceFormat.XMIND8 if has_content_xml else _json_flavour(zf, names)

    return ArchiveInfo(
        path=str(path),
        entries=entries,
        has_content_xml=has_content_xml,
        has_content_json=has_content_json,
        has_manifest_xml=has_manifest_xml,
        has_manifest_json=has_manifest_json,
        encrypted=encrypted,
        source_format=source_format,
    )


def _json_flavour(zf: zipfile.ZipFile, names: set[str]) -> SourceFormat:
    """Distinguish XMind Zen / 2020+ from 2026-era files, when metadata allows it."""
    for candidate in ("metadata.json", "manifest.json"):
        if candidate not in names:
            continue
        raw = _load_json_bytes(zf.read(candidate))
        if not raw:
            continue
        blob = json.dumps(raw, ensure_ascii=False)
        if "2026" in blob:
            return SourceFormat.XMIND_2026
    return SourceFormat.XMIND_ZEN


def detect_format(path: Path) -> SourceFormat:
    return inspect_archive(path).source_format
