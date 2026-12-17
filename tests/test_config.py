"""Tests for configuration loading."""

from __future__ import annotations

import json

from output_values.config import (
    CONFIG_FILENAME,
    ENV_PREFIX,
    OutputValuesConfig,
    load_config,
)


def test_defaults():
    config = load_config(None, environ={})
    assert config.enabled is True
    assert config.include == frozenset()
    assert config.exclude == frozenset()
    assert config.types == frozenset(
        {"STRING", "INT", "FLOAT", "BOOLEAN", "COMBO"}
    )


def test_reads_json_file(tmp_path):
    (tmp_path / CONFIG_FILENAME).write_text(
        json.dumps(
            {
                "enabled": False,
                "include": ["NodeA", "NodeB"],
                "exclude": ["NodeC"],
                "types": ["STRING", "INT"],
            }
        ),
        encoding="utf-8",
    )
    config = load_config(str(tmp_path), environ={})
    assert config.enabled is False
    assert config.include == frozenset({"NodeA", "NodeB"})
    assert config.exclude == frozenset({"NodeC"})
    assert config.types == frozenset({"STRING", "INT"})


def test_environment_overrides_file(tmp_path):
    (tmp_path / CONFIG_FILENAME).write_text(
        json.dumps({"enabled": True, "exclude": ["NodeA"]}), encoding="utf-8"
    )
    config = load_config(
        str(tmp_path),
        environ={
            ENV_PREFIX + "ENABLED": "0",
            ENV_PREFIX + "EXCLUDE": "NodeB, NodeC",
            ENV_PREFIX + "TYPES": "STRING",
        },
    )
    assert config.enabled is False
    assert config.exclude == frozenset({"NodeB", "NodeC"})
    assert config.types == frozenset({"STRING"})


def test_bad_json_file_is_ignored(tmp_path):
    (tmp_path / CONFIG_FILENAME).write_text("{not json", encoding="utf-8")
    config = load_config(str(tmp_path), environ={})
    assert config.enabled is True


def test_allows_node():
    config = OutputValuesConfig(
        include=frozenset({"A"}),
        exclude=frozenset({"B"}),
    )
    assert config.allows_node("A") is True
    assert config.allows_node("B") is False
    assert config.allows_node("C") is False
