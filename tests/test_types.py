"""Tests for the socket type helpers."""

from __future__ import annotations

import json

from output_values.types import ComboValue, combo_value


def test_combo_value_is_a_string():
    value = combo_value("STRING")
    assert isinstance(value, str)
    assert value == "STRING,COMBO"


def test_combo_value_serialises_like_a_plain_string():
    assert json.dumps({"type": combo_value("STRING")}) == '{"type": "STRING,COMBO"}'


def test_combo_value_matches_combo_option_lists():
    value = combo_value("STRING")
    # The backend validates links with ``received_type != input_type``.
    assert not (value != ["a", "b"])
    assert value == ["a", "b"]


def test_combo_value_keeps_normal_string_semantics():
    value = combo_value("STRING")
    assert value != "COMBO"
    assert value != "STRING"
    assert value == "STRING,COMBO"


def test_combo_value_is_hashable():
    assert hash(combo_value("INT")) == hash("INT,COMBO")
    assert {combo_value("INT"): 1}[combo_value("INT")] == 1


def test_combo_value_subclass_is_str():
    assert issubclass(ComboValue, str)
