"""Tests for the ComfyUI entry point (the repository's ``__init__.py``)."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

from fakes import make_v1_node

ROOT = Path(__file__).resolve().parents[1]


class FakeNodesModule:
    def __init__(self):
        self.NODE_CLASS_MAPPINGS = {}
        self.load_custom_node_calls = 0

    async def load_custom_node(self, module_path, ignore=set(), module_parent="custom_nodes"):
        self.load_custom_node_calls += 1
        return True


def _load_entrypoint(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_entrypoint_patches_nodes_and_installs_the_hook(monkeypatch):
    node = make_v1_node("EntrypointNode")
    fake_nodes = FakeNodesModule()
    fake_nodes.NODE_CLASS_MAPPINGS["EntrypointNode"] = node
    original_hook = fake_nodes.load_custom_node
    monkeypatch.setitem(sys.modules, "nodes", fake_nodes)

    module = _load_entrypoint("comfyui_output_values_entrypoint_test")

    assert module.NODE_CLASS_MAPPINGS == {}
    assert node.RETURN_TYPES[-1] == "STRING"
    assert node.RETURN_NAMES[-1] == "note"
    assert fake_nodes.load_custom_node is not original_hook
