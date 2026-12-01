"""Regression tests for the code-review fixes."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from xmind2obsidian import ConvertOptions, convert_directory, convert_file
from xmind2obsidian.adapters.archive import (
    _json_declares_encryption,
    _manifest_declares_encryption,
)


def _topic(title: str, children: list[dict] | None = None) -> dict:
    node: dict = {"id": title, "title": title}
    if children:
        node["children"] = {"attached": children}
    return node


def _write(
    path: Path,
    sheets: list[dict],
    manifest_xml: str | None = None,
    manifest_json: dict | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("content.json", json.dumps(sheets, ensure_ascii=False))
        zf.writestr("metadata.json", "{}")
        if manifest_xml:
            zf.writestr("META-INF/manifest.xml", manifest_xml)
        if manifest_json is not None:
            zf.writestr("manifest.json", json.dumps(manifest_json, ensure_ascii=False))
    return path


def _sheet(sheet_id: str, title: str, root: dict) -> dict:
    return {"id": sheet_id, "title": title, "rootTopic": root}


# 1. overwrite reruns are idempotent --------------------------------------------
def test_overwrite_rerun_does_not_mint_new_numbered_copies(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "dup.xmind",
        [
            _sheet("s1", "Same", _topic("r1", [_topic("a")])),
            _sheet("s2", "Same", _topic("r2", [_topic("b")])),
        ],
    )
    out = tmp_path / "out"
    options = ConvertOptions(split_sheets=True, overwrite=True)
    names: list[list[str]] = []
    for _ in range(3):
        result = convert_file(source, out, options)
        assert result.success
        names.append(sorted(p.name for p in out.glob("*.md")))
    assert names[0] == names[1] == names[2] == ["dup - Same (2).md", "dup - Same.md"]


def test_overwrite_batch_same_names_are_stable(tmp_path: Path) -> None:
    for sub in ("a", "b"):
        _write(tmp_path / "in" / sub / "x.xmind", [_sheet("s", sub, _topic(sub, [_topic("c")]))])
    out = tmp_path / "out"
    options = ConvertOptions(recursive=True, preserve_subdirs=False, overwrite=True)
    for _ in range(3):
        convert_directory(tmp_path / "in", out, options)
    assert sorted(p.name for p in out.glob("*.md")) == ["x (2).md", "x.md"]


def test_overwrite_rewrites_plain_name_when_content_changes(tmp_path: Path) -> None:
    source = tmp_path / "n.xmind"
    out = tmp_path / "out"
    _write(source, [_sheet("s", "S", _topic("old", [_topic("a")]))])
    convert_file(source, out, ConvertOptions(overwrite=True))
    _write(source, [_sheet("s", "S", _topic("new", [_topic("a")]))])
    convert_file(source, out, ConvertOptions(overwrite=True))
    assert [p.name for p in out.glob("*.md")] == ["n.md"]
    assert "new" in (out / "n.md").read_text(encoding="utf-8")


# 2. .mmd holds one diagram per file ----------------------------------------------
def test_split_sheet_writes_one_mmd_per_branch(tmp_path: Path) -> None:
    branches = [_topic(f"b{i}", [_topic(f"b{i}c{j}") for j in range(5)]) for i in range(4)]
    source = _write(tmp_path / "big.xmind", [_sheet("s", "S", _topic("root", branches))])
    out = tmp_path / "out"
    result = convert_file(source, out, ConvertOptions(output_format="mmd", max_nodes_per_graph=10))
    assert result.success
    assert len(result.outputs) == 4
    for name in result.outputs:
        text = (out / name).read_text(encoding="utf-8")
        assert text.count("flowchart ") == 1


def test_unsplit_sheet_keeps_plain_mmd_name(tmp_path: Path) -> None:
    source = _write(tmp_path / "s.xmind", [_sheet("s", "S", _topic("r", [_topic("a")]))])
    result = convert_file(source, tmp_path / "out", ConvertOptions(output_format="mmd"))
    assert result.outputs == ["s.mmd"]


# 3. encryption detection looks at elements, not substrings ------------------------
_MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">
 <file-entry full-path="content.xml" media-type="text/xml">{inner}</file-entry>
 <file-entry full-path="attachments/encryption-diagram.png" media-type="image/png"/>
</manifest>"""


def test_attachment_named_encryption_is_not_flagged() -> None:
    assert not _manifest_declares_encryption(_MANIFEST.format(inner="").encode())


def test_real_encryption_data_is_flagged() -> None:
    inner = '<encryption-data algorithm-name="AES"/>'
    assert _manifest_declares_encryption(_MANIFEST.format(inner=inner).encode())


def test_malformed_manifest_keeps_conservative_behaviour() -> None:
    assert _manifest_declares_encryption(b"<manifest><encryption-data")
    assert not _manifest_declares_encryption(b"<manifest><file-entry")


def test_doctype_manifest_matches_the_element_not_the_word() -> None:
    """A DOCTYPE abort must not turn an attachment path into "encrypted"."""
    doctype = b'<?xml version="1.0"?><!DOCTYPE manifest [<!ENTITY x "y">]>'
    clean = doctype + b'<manifest><file-entry full-path="content.xml"/></manifest>'
    attachment = (
        doctype
        + b'<manifest><file-entry full-path="attachments/encryption-diagram.png"/></manifest>'
    )
    encrypted = doctype + b'<manifest><encryption-data algorithm-name="AES"/></manifest>'
    assert not _manifest_declares_encryption(clean)
    assert not _manifest_declares_encryption(attachment)
    assert _manifest_declares_encryption(encrypted)


def test_map_with_encryption_named_attachment_converts(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "att.xmind",
        [_sheet("s", "S", _topic("r", [_topic("a")]))],
        manifest_xml=_MANIFEST.format(inner=""),
    )
    assert convert_file(source, tmp_path / "out").success


# 4. JSON manifests look at keys, at any depth --------------------------------------
def test_nested_json_encryption_data_is_flagged(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "enc.xmind",
        [_sheet("s", "S", _topic("r"))],
        manifest_json={"file-entries": {"content.json": {"encryption-data": {"algorithm": "AES"}}}},
    )
    result = convert_file(source, tmp_path / "out")
    assert not result.success
    assert "已加密" in (result.error or "")


def test_json_attachment_named_encryption_is_not_flagged(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "att.xmind",
        [_sheet("s", "S", _topic("r"))],
        manifest_json={
            "file-entries": {"attachments/encryption-diagram.png": {"media-type": "image/png"}}
        },
    )
    assert convert_file(source, tmp_path / "out").success


def test_top_level_json_encrypted_flag_is_still_flagged(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "flag.xmind",
        [_sheet("s", "S", _topic("r"))],
        manifest_json={"encrypted": True},
    )
    assert "已加密" in (convert_file(source, tmp_path / "out").error or "")


def test_plain_manifest_json_is_not_flagged() -> None:
    assert not _json_declares_encryption({"file-entries": {"content.json": {"media-type": "text"}}})


def test_json_manifest_list_container_is_walked(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "list.xmind",
        [_sheet("s", "S", _topic("r"))],
        manifest_json={"file-entries": [{"encryption-data": {"algorithm": "AES"}}]},
    )
    assert "已加密" in (convert_file(source, tmp_path / "out").error or "")
