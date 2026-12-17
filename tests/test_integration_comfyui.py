"""Integration tests against a real ComfyUI installation.

These tests are skipped when ComfyUI (and its dependencies) are not
importable, which is the case in a plain checkout of this repository.
"""

from __future__ import annotations

import pytest

try:
    from comfy_api.latest import io
except Exception as exc:  # pragma: no cover - depends on the host installation
    pytest.skip(f"ComfyUI's V3 API is not importable: {exc}", allow_module_level=True)

from output_values import OutputValuesConfig, patch_node_class  # noqa: E402


class RealV3(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="RealV3OutputValuesTest",
            inputs=[
                io.Int.Input("count", default=1),
                io.String.Input("name", default="x"),
            ],
            outputs=[io.Int.Output("out")],
        )

    @classmethod
    def execute(cls, count, name) -> io.NodeOutput:
        return io.NodeOutput(count)


def test_real_v3_node_gets_value_outputs():
    config = OutputValuesConfig()
    assert patch_node_class("RealV3OutputValuesTest", RealV3, config) is True

    info = RealV3.GET_NODE_INFO_V1()
    assert info["output"] == ["INT", "INT", "STRING"]
    assert info["output_name"] == ["out", "count", "name"]
    assert len(info["output_is_list"]) == 3

    result = RealV3.EXECUTE_NORMALIZED(count=2, name="n")
    assert result.result == (2, 2, "n")
