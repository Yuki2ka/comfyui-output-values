"""ComfyUI Output Values.

A custom node that adds an *output socket* for every widget input of every
node.  The value that a node receives on an input (the value of its widget, or
the value coming from a link) is echoed on the matching output socket, so it
can be routed elsewhere with an ordinary connection.

Example: connect the ``lora_name`` output of a *Load LoRA* node to the
``filename_prefix`` input of *Save Image* to use the LoRA file name as the
output file name.

The implementation is pure Python: it appends the extra outputs to
``RETURN_TYPES``/``RETURN_NAMES`` (legacy nodes) or to the V3 schema payload,
and appends the corresponding values to the node's return value.  The ComfyUI
frontend builds its sockets from ``/object_info``, so no JavaScript changes are
required.
"""

from __future__ import annotations

import logging
import os
import sys

__version__ = "0.1.0"

NODE_CLASS_MAPPINGS: dict = {}
NODE_DISPLAY_NAME_MAPPINGS: dict = {}

# Served at /extensions/comfyui-output-values/ by ComfyUI.  The JavaScript
# only improves the socket layout; the backend feature works without it.
WEB_DIRECTORY = "./js"

_LOG = logging.getLogger("comfyui-output-values")
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))

# ComfyUI imports this directory as a package, so a relative import is the
# normal path.  Tools such as pytest may import ``__init__.py`` as a
# stand-alone module; fall back to an absolute import for those cases.
try:
    from .output_values import install_late_load_hook, load_config, patch_all
except ImportError:  # pragma: no cover - tooling imports
    if _PACKAGE_DIR not in sys.path:
        sys.path.insert(0, _PACKAGE_DIR)
    from output_values import install_late_load_hook, load_config, patch_all


def _bootstrap() -> None:
    """Apply the patch to all nodes that are already registered."""

    config = load_config(_PACKAGE_DIR)
    if not config.enabled:
        _LOG.info("Output Values: disabled by configuration")
        return

    try:
        patched = patch_all(config)
    except Exception:
        _LOG.exception("Output Values: could not patch the registered nodes")
        return

    try:
        install_late_load_hook(config)
    except Exception:
        _LOG.exception("Output Values: could not install the late-load hook")

    _LOG.info(
        "Output Values %s: added value outputs to %d node class(es)",
        __version__,
        patched,
    )


_bootstrap()
