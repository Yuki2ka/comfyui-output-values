"""ComfyUI Output Values - expose every node's widget values as outputs."""

from __future__ import annotations

from .config import OutputValuesConfig, load_config
from .patcher import (
    ExtraOutput,
    install_late_load_hook,
    iter_extras,
    patch_all,
    patch_node_class,
)

__all__ = [
    "ExtraOutput",
    "OutputValuesConfig",
    "install_late_load_hook",
    "iter_extras",
    "load_config",
    "patch_all",
    "patch_node_class",
]
