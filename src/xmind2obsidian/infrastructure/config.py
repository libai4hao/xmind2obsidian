"""TOML configuration loading (stdlib ``tomllib``, no PyYAML dependency)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from ..core.errors import InputNotFoundError, InvalidInputError
from ..core.models import NodeType
from ..core.options import ConvertOptions
from ..core.rule_engine import DEFAULT_RULES, RuleSet, clone_rules


@dataclass(slots=True)
class AppConfig:
    options: ConvertOptions
    log_level: str = "INFO"
    log_dir: str | None = None
    #: keys that are not part of the schema; the CLI reports them instead of
    #: silently falling back to defaults (a typo such as ``max_nodes``).
    unknown_keys: tuple[str, ...] = ()


_DEFAULTS = ConvertOptions()

_ALLOWED_KEYS: dict[str, frozenset[str]] = {
    "convert": frozenset(
        {
            "direction",
            "mode",
            "format",
            "split_sheets",
            "preserve_subdirs",
            "overwrite",
            "recursive",
            "include_id_map",
            "include_timestamp",
            "split_large_sheets",
            "max_nodes_per_graph",
            "max_edges_per_graph",
            "max_chars_per_graph",
            "empty_title_label",
            "backend",
            "report",
        }
    ),
    "rules": frozenset(
        {
            "decision_suffixes",
            "decision_keywords",
            "condition_labels",
            "start_keywords",
            "end_keywords",
            "marker_type_map",
        }
    ),
    "logging": frozenset({"level", "dir"}),
}


def _unknown_keys(raw: dict) -> tuple[str, ...]:
    unknown: list[str] = []
    for section, value in raw.items():
        if section not in _ALLOWED_KEYS:
            unknown.append(str(section))
            continue
        if isinstance(value, dict):
            for key in value:
                if str(key) not in _ALLOWED_KEYS[section]:
                    unknown.append(f"{section}.{key}")
    return tuple(unknown)


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    if not config_path.exists():
        raise InputNotFoundError(f"配置文件不存在：{config_path}")
    if not config_path.is_file():
        raise InvalidInputError(f"配置路径不是文件：{config_path}")
    try:
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise InvalidInputError(f"配置文件不是有效 TOML：{config_path}（{exc}）") from exc
    except OSError as exc:
        raise InvalidInputError(f"无法读取配置文件 {config_path}：{exc}") from exc

    for section in _ALLOWED_KEYS:
        value = raw.get(section, {})
        if not isinstance(value, dict):
            raise InvalidInputError(f"{section} 必须是表（字典）")

    convert = raw.get("convert", {})
    logging_section = raw.get("logging", {})

    options = ConvertOptions(
        direction=str(convert.get("direction", _DEFAULTS.direction)),
        mode=str(convert.get("mode", _DEFAULTS.mode)),
        output_format=str(convert.get("format", _DEFAULTS.output_format)),
        split_sheets=_as_bool(convert, "split_sheets", _DEFAULTS.split_sheets),
        preserve_subdirs=_as_bool(convert, "preserve_subdirs", _DEFAULTS.preserve_subdirs),
        overwrite=_as_bool(convert, "overwrite", _DEFAULTS.overwrite),
        recursive=_as_bool(convert, "recursive", _DEFAULTS.recursive),
        include_id_map=_as_bool(convert, "include_id_map", _DEFAULTS.include_id_map),
        include_timestamp=_as_bool(convert, "include_timestamp", _DEFAULTS.include_timestamp),
        split_large_sheets=_as_bool(convert, "split_large_sheets", _DEFAULTS.split_large_sheets),
        max_nodes_per_graph=_as_int(convert, "max_nodes_per_graph", _DEFAULTS.max_nodes_per_graph),
        max_edges_per_graph=_as_int(convert, "max_edges_per_graph", _DEFAULTS.max_edges_per_graph),
        max_chars_per_graph=_as_int(convert, "max_chars_per_graph", _DEFAULTS.max_chars_per_graph),
        empty_title_label=str(convert.get("empty_title_label", _DEFAULTS.empty_title_label)),
        backend=str(convert.get("backend", _DEFAULTS.backend)),
        report=_as_bool(convert, "report", _DEFAULTS.report),
        rules=_parse_rules(raw.get("rules", {})),
    )
    options.validate()

    return AppConfig(
        options=options,
        log_level=str(logging_section.get("level", "INFO")),
        log_dir=str(logging_section["dir"]) if logging_section.get("dir") else None,
        unknown_keys=_unknown_keys(raw),
    )


def _parse_rules(section: dict) -> RuleSet:
    if not section:
        return clone_rules()
    marker_map = section.get("marker_type_map") or {}
    if not isinstance(marker_map, dict):
        raise InvalidInputError("rules.marker_type_map 必须是表（字典）")
    valid_types = {member.value for member in NodeType}
    for marker, node_type in marker_map.items():
        if str(node_type) not in valid_types:
            raise InvalidInputError(
                f"rules.marker_type_map[{marker!r}] 的节点类型无效：{node_type!r}，"
                f"可选 {', '.join(sorted(valid_types))}"
            )
    return RuleSet(
        decision_suffixes=_as_tuple(section, "decision_suffixes", DEFAULT_RULES.decision_suffixes),
        decision_keywords=_as_tuple(section, "decision_keywords", DEFAULT_RULES.decision_keywords),
        condition_labels=_as_tuple(section, "condition_labels", DEFAULT_RULES.condition_labels),
        start_keywords=_as_tuple(section, "start_keywords", DEFAULT_RULES.start_keywords),
        end_keywords=_as_tuple(section, "end_keywords", DEFAULT_RULES.end_keywords),
        marker_type_map={str(key): str(value) for key, value in marker_map.items()},
    )


def _as_tuple(section: dict, key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = section.get(key, default)
    if not isinstance(value, (list, tuple)) or any(not isinstance(item, str) for item in value):
        raise InvalidInputError(f"rules.{key} 必须是字符串数组")
    return tuple(value)


def _as_bool(section: dict, key: str, default: bool) -> bool:
    value = section.get(key, default)
    if not isinstance(value, bool):
        raise InvalidInputError(f"convert.{key} 必须是 true / false")
    return value


def _as_int(section: dict, key: str, default: int) -> int:
    value = section.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInputError(f"convert.{key} 必须是整数")
    return value
