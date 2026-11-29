"""Archive inspection: format, encryption and entry availability.

XMind files are ZIP containers. Reading the central directory is enough to
classify them, so nothing is ever extracted to disk.
"""

from __future__ import annotations

import json
import re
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
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 10000
MAX_TOTAL_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024
MAX_COMPRESSION_RATIO = 1000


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
        if path.stat().st_size > MAX_ARCHIVE_BYTES:
            raise UnsupportedFormatError(
                f"XMind 压缩包过大：{path.name}（上限 {MAX_ARCHIVE_BYTES} 字节）"
            )
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise CorruptedFileError(f"不是有效的 XMind（ZIP）文件：{path.name}（{exc}）") from exc


def _validate_entry_info(info: zipfile.ZipInfo, name: str) -> zipfile.ZipInfo:
    if info.file_size > MAX_ENTRY_BYTES:
        raise UnsupportedFormatError(f"XMind 包内 {name} 过大，拒绝解析")
    if (
        info.file_size > 1024 * 1024
        and info.compress_size
        and info.file_size > info.compress_size * MAX_COMPRESSION_RATIO
    ):
        raise UnsupportedFormatError(f"XMind 包内 {name} 压缩比异常，拒绝解析")
    return info


def validate_entry(zf: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
    try:
        info = zf.getinfo(name)
    except KeyError as exc:
        raise UnsupportedFormatError(f"XMind 包内缺少 {name}") from exc
    return _validate_entry_info(info, name)


def read_entry(zf: zipfile.ZipFile, name: str) -> bytes:
    return zf.read(validate_entry(zf, name))


def _read_optional_entry(zf: zipfile.ZipFile, name: str) -> bytes | None:
    """Read an optional manifest entry, applying the same size limit."""
    try:
        info = zf.getinfo(name)
    except KeyError:
        return None
    _validate_entry_info(info, name)
    try:
        return zf.read(info)
    except (OSError, zipfile.BadZipFile):
        return None


def _load_json_bytes(data: bytes) -> dict | None:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def inspect_zip(zf: zipfile.ZipFile, path: Path) -> ArchiveInfo:
    """Classify an already opened container (avoids re-opening the archive)."""
    if path.suffix.lower() != ".xmind":
        raise InvalidInputError(f"不是 .xmind 文件：{path}")
    infos = zf.infolist()
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        raise UnsupportedFormatError(
            f"{path.name} 的 ZIP 条目数量超过上限（{MAX_ARCHIVE_ENTRIES}）"
        )
    if sum(info.file_size for info in infos) > MAX_TOTAL_UNCOMPRESSED_BYTES:
        raise UnsupportedFormatError(
            f"{path.name} 的解压后总大小超过上限（{MAX_TOTAL_UNCOMPRESSED_BYTES} 字节）"
        )
    entries = tuple(info.filename for info in infos)
    names = set(entries)
    has_content_xml = "content.xml" in names
    has_content_json = "content.json" in names
    has_manifest_xml = "META-INF/manifest.xml" in names
    has_manifest_json = "manifest.json" in names

    encrypted = False
    manifest_json: dict | None = None
    if has_manifest_xml:
        manifest = (_read_optional_entry(zf, "META-INF/manifest.xml") or b"").decode(
            "utf-8", errors="ignore"
        )
        if "encryption" in manifest.lower():
            encrypted = True
    if has_manifest_json:
        manifest_json = _load_json_bytes(_read_optional_entry(zf, "manifest.json") or b"") or {}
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

    source_format = (
        _json_flavour(zf, names, manifest_json) if has_content_json else SourceFormat.XMIND8
    )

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


def inspect_archive(path: Path) -> ArchiveInfo:
    if path.suffix.lower() != ".xmind":
        raise InvalidInputError(f"不是 .xmind 文件：{path}")
    with open_archive(path) as zf:
        return inspect_zip(zf, path)


_VERSION_TOKEN = re.compile(r"(?<![0-9])(?:2026\b|2[6-9]\.)")


def _version_string(raw: dict) -> str | None:
    """Pick the explicit version field, without scanning arbitrary metadata values."""
    for key in ("version", "appVersion", "app_version"):
        value = raw.get(key)
        if isinstance(value, str):
            return value
    creator = raw.get("creator")
    if isinstance(creator, dict):
        for key in ("version", "appVersion"):
            value = creator.get(key)
            if isinstance(value, str):
                return value
    return None


def _json_flavour(
    zf: zipfile.ZipFile,
    names: set[str],
    manifest_json: dict | None = None,
) -> SourceFormat:
    """Distinguish XMind Zen / 2020+ from 2026-era files, when metadata allows it.

    Only an explicit version field is inspected: matching the substring ``2026``
    anywhere in ``metadata.json`` (a filename, a sheet id, a date) used to flip
    ordinary Zen files into the 2026 flavour.
    """
    for candidate in ("metadata.json", "manifest.json"):
        if candidate not in names:
            continue
        if candidate == "manifest.json" and manifest_json is not None:
            raw = manifest_json
        else:
            raw = _load_json_bytes(_read_optional_entry(zf, candidate) or b"")
        if not raw:
            continue
        version = _version_string(raw)
        if version and _VERSION_TOKEN.search(version):
            return SourceFormat.XMIND_2026
    return SourceFormat.XMIND_ZEN


def detect_format(path: Path) -> SourceFormat:
    return inspect_archive(path).source_format
