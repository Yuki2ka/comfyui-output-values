"""Configuration for ComfyUI Output Values.

Settings are read from an optional ``output_values.json`` file that lives next
to the custom node's ``__init__.py`` and can be overridden with environment
variables.  Environment variables always win.

Supported keys
--------------
``enabled`` (bool)
    Master switch.  Defaults to ``true``.
``include`` (list of node class names)
    When non-empty, only these node classes receive value outputs.
``exclude`` (list of node class names)
    These node classes are left untouched.
``types`` (list of socket types)
    Which widget types are exposed.  Defaults to ``STRING``, ``INT``, ``FLOAT``,
    ``BOOLEAN`` and ``COMBO``.

Environment variables
---------------------
``COMFYUI_OUTPUT_VALUES_ENABLED``
    ``1``/``0`` (also accepts ``true``/``false``).
``COMFYUI_OUTPUT_VALUES_INCLUDE``
    Comma separated node class names.
``COMFYUI_OUTPUT_VALUES_EXCLUDE``
    Comma separated node class names.
``COMFYUI_OUTPUT_VALUES_TYPES``
    Comma separated socket types.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Mapping

LOG = logging.getLogger("comfyui-output-values")

ENV_PREFIX = "COMFYUI_OUTPUT_VALUES_"
CONFIG_FILENAME = "output_values.json"

DEFAULT_TYPES = ("STRING", "INT", "FLOAT", "BOOLEAN", "COMBO")

_TRUE_VALUES = {"1", "true", "yes", "on", "y"}
_FALSE_VALUES = {"0", "false", "no", "off", "n"}


@dataclass(frozen=True)
class OutputValuesConfig:
    """Runtime configuration of the patcher."""

    enabled: bool = True
    include: frozenset[str] = frozenset()
    exclude: frozenset[str] = frozenset()
    types: frozenset[str] = frozenset(DEFAULT_TYPES)

    def allows_node(self, name: str) -> bool:
        """Whether ``name`` should receive value outputs."""

        if name in self.exclude:
            return False
        if self.include and name not in self.include:
            return False
        return True


def _parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE_VALUES:
        return True
    if text in _FALSE_VALUES:
        return False
    return default


def _parse_set(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        return {item.strip() for item in value.split(",") if item.strip()}
    if isinstance(value, (list, tuple, set, frozenset)):
        result: set[str] = set()
        for item in value:
            text = str(item).strip()
            if text:
                result.add(text)
        return result
    return set()


def _read_file(package_dir: str | None) -> dict[str, Any]:
    if not package_dir:
        return {}
    path = os.path.join(package_dir, CONFIG_FILENAME)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        LOG.exception("Output Values: could not read %s", path)
        return {}
    if not isinstance(data, dict):
        LOG.warning("Output Values: %s must contain a JSON object.", path)
        return {}
    return data


def load_config(
    package_dir: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> OutputValuesConfig:
    """Load the configuration from ``output_values.json`` and the environment."""

    env = os.environ if environ is None else environ
    data = _read_file(package_dir)

    enabled = _parse_bool(data.get("enabled"), True)
    include = _parse_set(data.get("include"))
    exclude = _parse_set(data.get("exclude"))
    types = _parse_set(data.get("types")) or set(DEFAULT_TYPES)

    enabled = _parse_bool(env.get(ENV_PREFIX + "ENABLED"), enabled)
    env_include = _parse_set(env.get(ENV_PREFIX + "INCLUDE"))
    if env_include:
        include = env_include
    env_exclude = _parse_set(env.get(ENV_PREFIX + "EXCLUDE"))
    if env_exclude:
        exclude = env_exclude
    env_types = _parse_set(env.get(ENV_PREFIX + "TYPES"))
    if env_types:
        types = env_types

    return OutputValuesConfig(
        enabled=enabled,
        include=frozenset(include),
        exclude=frozenset(exclude),
        types=frozenset(types),
    )
