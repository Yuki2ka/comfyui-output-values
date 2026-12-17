"""Tests for the patch-all entry point and the late custom-node hook."""

from __future__ import annotations

import asyncio

from output_values import OutputValuesConfig, install_late_load_hook, patch_all

from fakes import make_v1_node


class FakeNodesModule:
    """Minimal stand-in for ComfyUI's ``nodes`` module."""

    def __init__(self, node_class):
        self.NODE_CLASS_MAPPINGS = {}
        self._node_class = node_class

    async def load_custom_node(self, module_path, ignore=set(), module_parent="custom_nodes"):
        self.NODE_CLASS_MAPPINGS["LateNode"] = self._node_class
        return True


def test_patch_all_patches_every_registered_node():
    first = make_v1_node("FirstNode")
    second = make_v1_node("SecondNode")

    patched = patch_all(OutputValuesConfig(), {"FirstNode": first, "SecondNode": second})

    assert patched == 2
    assert first.RETURN_TYPES[-1] == "STRING"
    assert second.RETURN_TYPES[-1] == "STRING"


def test_patch_all_respects_the_config():
    node = make_v1_node("FirstNode")
    assert patch_all(OutputValuesConfig(enabled=False), {"FirstNode": node}) == 0
    assert node.RETURN_TYPES == ("MODEL",)


def test_late_loaded_custom_nodes_are_patched():
    node = make_v1_node("LateNode")
    fake_nodes = FakeNodesModule(node)

    assert install_late_load_hook(OutputValuesConfig(), fake_nodes) is True
    assert asyncio.run(fake_nodes.load_custom_node("custom_nodes/late")) is True

    assert "LateNode" in fake_nodes.NODE_CLASS_MAPPINGS
    assert node.RETURN_TYPES == (
        "MODEL",
        "STRING,COMBO",
        "FLOAT",
        "BOOLEAN",
        "STRING",
    )


def test_late_load_hook_is_installed_once():
    fake_nodes = FakeNodesModule(make_v1_node("LateNode"))
    assert install_late_load_hook(OutputValuesConfig(), fake_nodes) is True
    assert install_late_load_hook(OutputValuesConfig(), fake_nodes) is False
