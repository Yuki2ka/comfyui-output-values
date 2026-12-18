"""Tests for the legacy (V1) node patcher."""

from __future__ import annotations

import asyncio
import json

import pytest

from output_values import OutputValuesConfig, patch_node_class
from output_values.patcher import _PATCHED_FLAG

from fakes import (
    FakeV1AsyncNode,
    FakeV1DictNode,
    FakeV1ListInputNode,
    make_v1_node,
)

try:
    from comfy_execution.graph_utils import ExecutionBlocker
except Exception:  # pragma: no cover - only available inside ComfyUI

    class ExecutionBlocker:  # type: ignore[no-redef]
        def __init__(self, message=None):
            self.message = message


def _patch(cls, config=None, name=None):
    return patch_node_class(name or cls.__name__, cls, config or OutputValuesConfig())


def _node_info(cls):
    """Mirror the relevant part of ``server.node_info`` for assertions."""

    output = cls.RETURN_TYPES
    return {
        "output": output,
        "output_name": cls.RETURN_NAMES if hasattr(cls, "RETURN_NAMES") else output,
        "output_is_list": cls.OUTPUT_IS_LIST
        if hasattr(cls, "OUTPUT_IS_LIST")
        else [False] * len(output),
        "output_tooltips": cls.OUTPUT_TOOLTIPS
        if hasattr(cls, "OUTPUT_TOOLTIPS")
        else None,
    }


def test_adds_one_output_per_widget_input():
    node = make_v1_node()
    assert _patch(node) is True

    assert node.RETURN_TYPES == (
        "MODEL",
        "STRING,COMBO",
        "FLOAT",
        "BOOLEAN",
        "STRING",
    )
    assert node.RETURN_NAMES == ("MODEL", "lora_name", "strength", "enabled", "note")

    result = node().run(
        model="m",
        lora_name="a.safetensors",
        strength=0.5,
        enabled=True,
        note="hi",
    )
    assert result == ("m", "a.safetensors", 0.5, True, "hi")


def test_skips_link_inputs_and_hidden_inputs():
    node = make_v1_node()
    _patch(node)
    # ``model`` (MODEL) and the hidden ``prompt`` input are not exposed.
    assert "model" not in node.RETURN_NAMES[1:]
    assert "prompt" not in node.RETURN_NAMES


def test_object_info_payload_stays_consistent():
    node = make_v1_node()
    _patch(node)
    info = _node_info(node)
    assert len(info["output"]) == len(info["output_name"])
    assert len(info["output"]) == len(info["output_is_list"])
    assert json.dumps(info)  # must be JSON serialisable for /object_info


def test_frontend_accepts_the_union_type():
    def is_valid_connection(type_a, type_b):
        if not type_a or not type_b or type_a == type_b:
            return True
        type_a = str(type_a).lower()
        type_b = str(type_b).lower()
        if "," not in type_a and "," not in type_b:
            return type_a == type_b
        return any(
            is_valid_connection(a, b)
            for a in type_a.split(",")
            for b in type_b.split(",")
        )

    node = make_v1_node()
    _patch(node)
    combo = node.RETURN_TYPES[1]
    assert is_valid_connection(combo, "STRING") is True
    assert is_valid_connection(combo, "COMBO") is True
    assert is_valid_connection(combo, "INT") is False


def test_existing_names_are_preserved_and_collisions_avoided():
    node = make_v1_node(
        RETURN_TYPES=("MODEL", "MODEL"),
        RETURN_NAMES=("model", "lora_name"),
    )
    assert _patch(node) is True
    # Original names are kept; the colliding ``lora_name`` gets a suffix.
    assert node.RETURN_NAMES[:2] == ("model", "lora_name")
    assert node.RETURN_NAMES[2] == "lora_name_2"
    assert node.RETURN_TYPES[:2] == ("MODEL", "MODEL")


def test_dict_results_are_extended():
    node = make_v1_node(base=FakeV1DictNode)
    _patch(node)
    result = node().run_dict(
        model="m",
        lora_name="a",
        strength=1.0,
        enabled=False,
        note="",
    )
    assert result["ui"] == {"images": []}
    assert result["result"] == ("m", "a", 1.0, False, "")


def test_async_functions_are_supported():
    node = make_v1_node(base=FakeV1AsyncNode)
    _patch(node)
    result = asyncio.run(
        node().run_async(
            model="m",
            lora_name="a",
            strength=1.0,
            enabled=True,
            note="",
        )
    )
    assert result == ("m", "a", 1.0, True, "")


def test_staticmethod_functions_are_supported():
    from fakes import FakeV1StaticNode

    node = make_v1_node(base=FakeV1StaticNode)
    _patch(node)
    result = node.run_static(
        model="m",
        lora_name="a",
        strength=1.0,
        enabled=True,
        note="",
    )
    assert result == ("m", "a", 1.0, True, "")


def test_classmethod_functions_are_supported():
    from fakes import FakeV1ClassMethodNode

    node = make_v1_node(base=FakeV1ClassMethodNode)
    _patch(node)
    result = node.run_cls(
        model="m",
        lora_name="a",
        strength=1.0,
        enabled=True,
        note="",
    )
    assert result == ("m", "a", 1.0, True, "")


def test_input_is_list_nodes_flag_their_extra_outputs():
    node = make_v1_node(base=FakeV1ListInputNode)
    _patch(node)
    assert node.OUTPUT_IS_LIST == (False, True, True, True, True)
    result = node().run(
        model=["m"],
        lora_name=["a"],
        strength=[1.0],
        enabled=[True],
        note=[""],
    )
    assert result == (["m"], ["a"], [1.0], [True], [""])


def test_execution_blockers_are_returned_untouched():
    def run_blocked(self, model, lora_name, strength, enabled, note="", prompt=None):
        return ExecutionBlocker("nope")

    node = make_v1_node(FUNCTION="run_blocked", run_blocked=run_blocked)
    _patch(node)
    result = node().run_blocked(
        model="m",
        lora_name="a",
        strength=1.0,
        enabled=True,
        note="",
    )
    assert isinstance(result, ExecutionBlocker)


def test_patch_is_idempotent():
    node = make_v1_node()
    assert _patch(node) is True
    before = node.RETURN_TYPES
    assert _patch(node) is False
    assert node.RETURN_TYPES == before
    assert node.__dict__[_PATCHED_FLAG] is True


def test_subclass_with_inherited_function_is_patched():
    parent = make_v1_node("ParentNode")
    child = type("ChildNode", (parent,), {})

    assert _patch(parent) is True
    assert _patch(child) is True
    # Both classes have their own wrapper; the child does not double-append.
    assert child.RETURN_TYPES == (
        "MODEL",
        "STRING,COMBO",
        "FLOAT",
        "BOOLEAN",
        "STRING",
    )
    assert len(child.RETURN_TYPES) == len(child.RETURN_NAMES)
    assert child().run(
        model="m",
        lora_name="a",
        strength=1.0,
        enabled=True,
        note="",
    ) == ("m", "a", 1.0, True, "")


def test_type_filter():
    config = OutputValuesConfig(types=frozenset({"STRING"}))
    node = make_v1_node()
    assert _patch(node, config) is True
    # STRING and string-valued combos survive; INT/FLOAT/BOOLEAN do not.
    assert node.RETURN_TYPES == ("MODEL", "STRING,COMBO", "STRING")
    assert node.RETURN_NAMES == ("MODEL", "lora_name", "note")


def test_exclude_and_include():
    config = OutputValuesConfig(exclude=frozenset({"GeneratedV1Node"}))
    assert _patch(make_v1_node(), config) is False

    config = OutputValuesConfig(include=frozenset({"OtherNode"}))
    assert _patch(make_v1_node(), config) is False

    config = OutputValuesConfig(include=frozenset({"GeneratedV1Node"}))
    assert _patch(make_v1_node(), config) is True


def test_disabled_config_does_nothing():
    config = OutputValuesConfig(enabled=False)
    node = make_v1_node()
    assert _patch(node, config) is False
    assert node.RETURN_TYPES == ("MODEL",)


def test_tooltips_are_extended():
    node = make_v1_node(OUTPUT_TOOLTIPS=("the model",))
    _patch(node)
    assert node.OUTPUT_TOOLTIPS[-1] == "Value of the 'note' input."
    assert len(node.OUTPUT_TOOLTIPS) == len(node.RETURN_TYPES)


def test_execution_side_indexing_matches_the_declared_outputs():
    """Mirror ``execution.merge_result_data`` for a patched node."""

    node = make_v1_node()
    _patch(node)
    result = node().run(
        model="m",
        lora_name="a",
        strength=1.0,
        enabled=True,
        note="",
    )

    output_is_list = node.OUTPUT_IS_LIST if hasattr(node, "OUTPUT_IS_LIST") else None
    output_is_list = output_is_list or [False] * len(result)
    outputs = []
    for index, is_list in enumerate(output_is_list):
        if is_list:
            outputs.append([value for value in result[index : index + 1]])
        else:
            outputs.append([result[index]])

    assert outputs[0] == ["m"]
    assert outputs[1] == ["a"]
    assert outputs[2] == [1.0]


def test_lora_loader_subclass_does_not_mix_patched_parent_metadata():
    """Regression for ComfyUI's LoraLoaderModelOnly inheritance pattern."""

    class LoraLoader:
        @classmethod
        def INPUT_TYPES(cls):
            return {
                "required": {
                    "model": ("MODEL", {}),
                    "clip": ("CLIP", {}),
                    "lora_name": (["a.safetensors"], {}),
                    "strength_model": ("FLOAT", {}),
                    "strength_clip": ("FLOAT", {}),
                }
            }

        RETURN_TYPES = ("MODEL", "CLIP")
        OUTPUT_TOOLTIPS = ("modified model", "modified clip")
        FUNCTION = "load_lora"

        def load_lora(self, model, clip, lora_name, strength_model, strength_clip):
            return (model, clip)

    class LoraLoaderModelOnly(LoraLoader):
        @classmethod
        def INPUT_TYPES(cls):
            return {
                "required": {
                    "model": ("MODEL", {}),
                    "lora_name": (["a.safetensors"], {}),
                    "strength_model": ("FLOAT", {}),
                }
            }

        RETURN_TYPES = ("MODEL",)
        FUNCTION = "load_lora_model_only"

        def load_lora_model_only(self, model, lora_name, strength_model):
            return (self.load_lora(model, None, lora_name, strength_model, 0)[0],)

    assert _patch(LoraLoader) is True
    assert _patch(LoraLoaderModelOnly) is True

    # The child declares one regular output, not the parent's five outputs.
    assert LoraLoaderModelOnly.RETURN_TYPES == (
        "MODEL",
        "STRING,COMBO",
        "FLOAT",
    )
    assert LoraLoaderModelOnly.RETURN_NAMES == (
        "MODEL",
        "lora_name",
        "strength_model",
    )
    assert LoraLoaderModelOnly.OUTPUT_TOOLTIPS == (
        "modified model",
        "Value of the 'lora_name' input.",
        "Value of the 'strength_model' input.",
    )
    info = _node_info(LoraLoaderModelOnly)
    assert len(info["output"]) == len(info["output_name"])
    assert len(info["output"]) == len(info["output_tooltips"])

    result = LoraLoaderModelOnly().load_lora_model_only(
        model="m", lora_name="a.safetensors", strength_model=0.5
    )
    assert result == ("m", "a.safetensors", 0.5)
