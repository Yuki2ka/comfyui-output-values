"""Tests for the V3 (``comfy_api``) node patcher."""

from __future__ import annotations

import asyncio
import json

import pytest

import output_values.patcher as patcher
from output_values import OutputValuesConfig, patch_node_class
from output_values.patcher import _PATCHED_FLAG

from fakes import FakeV3AsyncNode, FakeV3ListNode, FakeV3NoOutputNode, make_v3_node


@pytest.fixture(autouse=True)
def _duck_typed_v3(monkeypatch):
    """Force the duck-typed V3 detection for the fake classes."""

    monkeypatch.setattr(patcher, "_V3_BASE", None)


def _patch(cls, config=None, name="GeneratedV3Node"):
    return patch_node_class(name, cls, config or OutputValuesConfig())


def test_adds_outputs_to_the_schema_derived_attributes():
    node = make_v3_node()
    assert _patch(node) is True

    assert node._RETURN_TYPES == ["MODEL", "STRING,COMBO", "INT", "STRING"]
    assert node._RETURN_NAMES == ["model", "name", "count", "note"]
    assert node._OUTPUT_IS_LIST == [False, False, False, False]
    assert len(node._OUTPUT_TOOLTIPS) == 4


def test_get_node_info_v1_includes_the_extra_outputs():
    node = make_v3_node()
    _patch(node)
    info = node.GET_NODE_INFO_V1()

    assert info["output"] == ["MODEL", "STRING,COMBO", "INT", "STRING"]
    assert info["output_name"] == ["model", "name", "count", "note"]
    assert info["output_is_list"] == [False, False, False, False]
    assert len(info["output_tooltips"]) == 4
    assert len(info["output_matchtypes"]) == 4
    assert json.dumps(info)


def test_execute_appends_the_widget_values():
    node = make_v3_node()
    _patch(node)
    result = node.EXECUTE_NORMALIZED(model="m", name="a", count=2, note="x")

    assert result.result == ("m", "a", 2, "x")


def test_async_execute_appends_the_widget_values():
    node = make_v3_node(base=FakeV3AsyncNode)
    _patch(node)
    result = asyncio.run(
        node.EXECUTE_NORMALIZED_ASYNC(model="m", name="a", count=2, note="x")
    )

    assert result.result == ("m", "a", 2, "x")


def test_nodes_without_declared_outputs_still_echo_values():
    node = make_v3_node(base=FakeV3NoOutputNode)
    assert _patch(node) is True
    assert node._RETURN_TYPES == ["STRING"]

    result = node.EXECUTE_NORMALIZED(text="hello")
    assert result.result == ("hello",)


def test_input_is_list_nodes_flag_their_extra_outputs():
    node = make_v3_node(base=FakeV3ListNode)
    _patch(node)
    assert node._OUTPUT_IS_LIST == [False, True, True, True]


def test_patch_is_idempotent():
    node = make_v3_node()
    assert _patch(node) is True
    before = list(node._RETURN_TYPES)
    assert _patch(node) is False
    assert node._RETURN_TYPES == before
    assert node.__dict__[_PATCHED_FLAG] is True


def test_subclass_does_not_double_append():
    parent = make_v3_node("ParentV3")
    child = type("ChildV3", (parent,), {})

    assert _patch(parent) is True
    assert _patch(child) is True

    assert child._RETURN_TYPES == ["MODEL", "STRING,COMBO", "INT", "STRING"]
    assert child._RETURN_NAMES == ["model", "name", "count", "note"]
    info = child.GET_NODE_INFO_V1()
    assert info["output"] == ["MODEL", "STRING,COMBO", "INT", "STRING"]
    assert info["output_name"] == ["model", "name", "count", "note"]
    assert child.EXECUTE_NORMALIZED(model="m", name="a", count=1, note="").result == (
        "m",
        "a",
        1,
        "",
    )


def test_disabled_config_does_nothing():
    node = make_v3_node()
    assert _patch(node, OutputValuesConfig(enabled=False)) is False
    node.GET_SCHEMA()
    assert node._RETURN_TYPES == ["MODEL"]


def test_type_filter():
    config = OutputValuesConfig(types=frozenset({"INT"}))
    node = make_v3_node()
    assert _patch(node, config) is True
    assert node._RETURN_TYPES == ["MODEL", "INT"]
    assert node._RETURN_NAMES == ["model", "count"]
