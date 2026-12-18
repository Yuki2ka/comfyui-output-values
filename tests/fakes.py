"""Test doubles that mimic the two ComfyUI node APIs."""

from __future__ import annotations

from typing import Any


class FakeV1Node:
    """A legacy (V1) node with a representative set of inputs."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": ("MODEL", {}),
                "lora_name": (
                    ["a.safetensors", "b.safetensors"],
                    {"default": "a.safetensors"},
                ),
                "strength": ("FLOAT", {"default": 1.0}),
                "enabled": ("BOOLEAN", {"default": True}),
            },
            "optional": {"note": ("STRING", {"default": ""})},
            "hidden": {"prompt": "PROMPT"},
        }

    RETURN_TYPES = ("MODEL",)
    FUNCTION = "run"

    def run(self, model, lora_name, strength, enabled, note="", prompt=None):
        return (model,)


class FakeV1DictNode(FakeV1Node):
    FUNCTION = "run_dict"

    def run_dict(self, model, lora_name, strength, enabled, note="", prompt=None):
        return {"ui": {"images": []}, "result": (model,)}


class FakeV1AsyncNode(FakeV1Node):
    FUNCTION = "run_async"

    async def run_async(self, model, lora_name, strength, enabled, note="", prompt=None):
        return (model,)


class FakeV1StaticNode(FakeV1Node):
    FUNCTION = "run_static"

    @staticmethod
    def run_static(model, lora_name, strength, enabled, note="", prompt=None):
        return (model,)


class FakeV1ClassMethodNode(FakeV1Node):
    FUNCTION = "run_cls"

    @classmethod
    def run_cls(cls, model, lora_name, strength, enabled, note="", prompt=None):
        return (model,)


class FakeV1ListInputNode(FakeV1Node):
    INPUT_IS_LIST = True


class FakeV1CollidingNode(FakeV1Node):
    RETURN_TYPES = ("MODEL", "MODEL")
    RETURN_NAMES = ("model", "lora_name")
    FUNCTION = "run"

    def run(self, model, lora_name, strength, enabled, note="", prompt=None):
        return (model, model)


class FakeNodeOutput:
    """Minimal stand-in for ``io.NodeOutput``."""

    def __init__(self, *args: Any, ui: Any = None, expand: Any = None, block_execution: Any = None):
        self.args = args
        self.ui = ui
        self.expand = expand
        self.block_execution = block_execution

    @property
    def result(self):
        return self.args if self.args else None


class FakeV3Base:
    """Mimics the V3 node base class contract used by the patcher."""

    _RETURN_TYPES = None
    _RETURN_NAMES = None
    _OUTPUT_IS_LIST = None
    _OUTPUT_TOOLTIPS = None
    _SCHEMA_TYPES = ["MODEL"]
    _SCHEMA_NAMES = ["model"]
    SCHEMA = None

    @classmethod
    def GET_SCHEMA(cls):
        # Like the real implementation, the info payload is rebuilt from the
        # schema, while execution uses the derived class attributes.  The
        # output cache is only populated when it is None; this matters when a
        # subclass inherits an already patched parent's cache.
        cls._SCHEMA_TYPES = ["MODEL"]
        cls._SCHEMA_NAMES = ["model"]
        if cls._RETURN_TYPES is None:
            cls._RETURN_TYPES = ["MODEL"]
            cls._RETURN_NAMES = ["model"]
            cls._OUTPUT_IS_LIST = [False]
            cls._OUTPUT_TOOLTIPS = [None]
        cls.SCHEMA = object()
        return cls.SCHEMA

    @classmethod
    def GET_NODE_INFO_V1(cls):
        return {
            "output": list(cls._SCHEMA_TYPES),
            "output_name": list(cls._SCHEMA_NAMES),
            "output_is_list": [False] * len(cls._SCHEMA_TYPES),
            "output_tooltips": [None] * len(cls._SCHEMA_TYPES),
            "output_matchtypes": [None] * len(cls._SCHEMA_TYPES),
        }

    @classmethod
    def EXECUTE_NORMALIZED(cls, *args, **kwargs):
        return cls.execute(*args, **kwargs)

    @classmethod
    async def EXECUTE_NORMALIZED_ASYNC(cls, *args, **kwargs):
        return await cls.execute(*args, **kwargs)


class FakeV3Node(FakeV3Base):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": ("MODEL", {}),
                "name": ("COMBO", {"options": ["a", "b"]}),
                "count": ("INT", {"default": 1}),
            },
            "optional": {"note": ("STRING", {"default": ""})},
        }

    @classmethod
    def execute(cls, model, name, count, note=""):
        return FakeNodeOutput(model)


class FakeV3ListNode(FakeV3Node):
    INPUT_IS_LIST = True


class FakeV3AsyncNode(FakeV3Node):
    @classmethod
    async def execute(cls, model, name, count, note=""):
        return FakeNodeOutput(model)


class FakeV3NoOutputNode(FakeV3Base):
    """A V3 node without declared outputs (e.g. an output-only node)."""

    @classmethod
    def GET_SCHEMA(cls):
        cls._SCHEMA_TYPES = []
        cls._SCHEMA_NAMES = []
        cls._RETURN_TYPES = []
        cls._RETURN_NAMES = []
        cls._OUTPUT_IS_LIST = []
        cls._OUTPUT_TOOLTIPS = []
        cls.SCHEMA = object()
        return cls.SCHEMA

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"text": ("STRING", {"default": "hello"})}}

    @classmethod
    def execute(cls, text):
        return FakeNodeOutput()


def make_v1_node(name="GeneratedV1Node", base=None, **attrs):
    """Build a fresh legacy node class (never patched before)."""

    return type(name, (base or FakeV1Node,), dict(attrs))


def make_v3_node(name="GeneratedV3Node", base=None, **attrs):
    """Build a fresh V3 node class (never patched before)."""

    return type(name, (base or FakeV3Node,), dict(attrs))
