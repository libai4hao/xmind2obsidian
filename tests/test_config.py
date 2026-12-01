"""Configuration loading tests (TOML -> ConvertOptions)."""

from __future__ import annotations

from pathlib import Path

import pytest

from xmind2obsidian.core.errors import InputNotFoundError, InvalidInputError
from xmind2obsidian.core.options import ConvertOptions
from xmind2obsidian.core.rule_engine import DEFAULT_RULES
from xmind2obsidian.infrastructure.config import load_config

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_default_config_file_matches_builtin_defaults() -> None:
    loaded = load_config(REPO_ROOT / "configs" / "default.toml")
    options = loaded.options

    assert options == ConvertOptions()
    assert options.rules == DEFAULT_RULES
    assert loaded.log_level == "INFO"


def test_config_overrides_are_applied(tmp_path: Path) -> None:
    config = tmp_path / "custom.toml"
    config.write_text(
        "\n".join(
            [
                "[convert]",
                'direction = "LR"',
                'mode = "flow"',
                "max_nodes_per_graph = 120",
                "overwrite = true",
                "[rules]",
                'start_keywords = ["开始"]',
                "[logging]",
                'level = "DEBUG"',
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_config(config)

    assert loaded.options.direction == "LR"
    assert loaded.options.mode == "flow"
    assert loaded.options.max_nodes_per_graph == 120
    assert loaded.options.overwrite is True
    assert loaded.options.rules.start_keywords == ("开始",)
    assert loaded.log_level == "DEBUG"


def test_wrong_type_is_rejected(tmp_path: Path) -> None:
    config = tmp_path / "bad.toml"
    config.write_text('[convert]\noverwrite = "yes"\n', encoding="utf-8")
    with pytest.raises(InvalidInputError):
        load_config(config)


def test_missing_config_file_raises(tmp_path: Path) -> None:
    with pytest.raises(InputNotFoundError):
        load_config(tmp_path / "missing.toml")


def test_invalid_option_values_are_rejected() -> None:
    with pytest.raises(InvalidInputError):
        ConvertOptions(direction="SIDEWAYS").validate()
    with pytest.raises(InvalidInputError):
        ConvertOptions(mode="graph").validate()
    with pytest.raises(InvalidInputError):
        ConvertOptions(output_format="pdf").validate()


@pytest.mark.parametrize("section", ['convert = "x"', 'rules = ["x"]', 'logging = "x"'])
def test_wrong_section_type_is_rejected(tmp_path: Path, section: str) -> None:
    config = tmp_path / "bad-section.toml"
    config.write_text(section + "\n", encoding="utf-8")

    with pytest.raises(InvalidInputError):
        load_config(config)


def test_directory_config_path_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError):
        load_config(tmp_path)


def test_default_rule_maps_are_not_shared() -> None:
    first = ConvertOptions()
    second = ConvertOptions()

    first.rules.marker_type_map["custom"] = "start"

    assert "custom" not in second.rules.marker_type_map
    assert "custom" not in DEFAULT_RULES.marker_type_map


def test_unknown_sections_and_keys_are_collected(tmp_path: Path) -> None:
    config = tmp_path / "typo.toml"
    config.write_text(
        "\n".join(["[convertion]", "x = 1", "[convert]", "max_nodes = 10"]),
        encoding="utf-8",
    )

    loaded = load_config(config)

    assert loaded.unknown_keys == ("convertion", "convert.max_nodes")
    assert loaded.options == ConvertOptions()


def test_broken_toml_is_rejected(tmp_path: Path) -> None:
    config = tmp_path / "broken.toml"
    config.write_text('[convert\ndirection = "LR"\n', encoding="utf-8")

    with pytest.raises(InvalidInputError, match="不是有效 TOML"):
        load_config(config)


def test_non_utf8_config_is_rejected(tmp_path: Path) -> None:
    config = tmp_path / "gbk.toml"
    config.write_bytes("# 中文注释\n[convert]\n".encode("gbk"))

    with pytest.raises(InvalidInputError):
        load_config(config)


def test_marker_type_map_must_be_a_table(tmp_path: Path) -> None:
    config = tmp_path / "markers.toml"
    config.write_text('[rules]\nmarker_type_map = "priority-1"\n', encoding="utf-8")

    with pytest.raises(InvalidInputError, match="marker_type_map"):
        load_config(config)


def test_rule_lists_must_be_string_arrays(tmp_path: Path) -> None:
    config = tmp_path / "rules.toml"
    config.write_text("[rules]\ncondition_labels = [1, 2]\n", encoding="utf-8")

    with pytest.raises(InvalidInputError, match="字符串数组"):
        load_config(config)


def test_max_nodes_must_be_a_plain_integer(tmp_path: Path) -> None:
    config = tmp_path / "nodes.toml"
    config.write_text("[convert]\nmax_nodes_per_graph = true\n", encoding="utf-8")

    with pytest.raises(InvalidInputError, match="整数"):
        load_config(config)


def test_option_validation_covers_backend_and_node_limit() -> None:
    with pytest.raises(InvalidInputError, match="backend"):
        ConvertOptions(backend="magic").validate()
    with pytest.raises(InvalidInputError, match="整数"):
        ConvertOptions(max_nodes_per_graph=True).validate()
    with pytest.raises(InvalidInputError, match="大于 0"):
        ConvertOptions(max_nodes_per_graph=0).validate()
