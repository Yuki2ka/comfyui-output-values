"""Core patching logic.

ComfyUI separates a node's *declaration* from its *implementation*:

* ``/object_info`` (built by :func:`server.node_info`) tells the frontend how
  many sockets a node has.  For legacy ("V1") nodes it reads ``RETURN_TYPES``
  and ``RETURN_NAMES``; for V3 nodes (``comfy_api``) it calls
  ``GET_NODE_INFO_V1()``.
* During execution, ``execution.get_output_data`` stores the tuple returned by
  the node's ``FUNCTION`` and a downstream node reads
  ``outputs[node_id][slot_index]``.

Adding a socket is therefore a matter of appending to both sides in the same
order:

1. append the new output type to ``RETURN_TYPES`` (V1) or to the schema-derived
   ``_RETURN_TYPES`` / ``GET_NODE_INFO_V1`` payload (V3);
2. append the widget's value to the value returned by the node function.

This module implements both halves for every node class that is registered in
``nodes.NODE_CLASS_MAPPINGS``.  It deliberately does **not** import anything
from ``comfy_api.latest`` so that it keeps working on installations where the
V3 API is not available.
"""

from __future__ import annotations

import functools
import inspect
import logging
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Sequence

from .config import OutputValuesConfig
from .types import combo_value

LOG = logging.getLogger("comfyui-output-values")

PRIMITIVE_TYPES = ("INT", "FLOAT", "STRING", "BOOLEAN")
COMBO_TYPE = "COMBO"

_PATCHED_FLAG = "_output_values_patched"
_ORIGINAL_METADATA_FLAG = "_output_values_original_metadata"
_HOOK_FLAG = "_output_values_load_hook"
_MISSING = object()

# V1 nodes commonly inherit these attributes from a parent class.  Keep the
# pre-patch values so that patching a parent does not change what a subclass
# considers its own original outputs.
_V1_METADATA_KEYS = (
    "RETURN_TYPES",
    "RETURN_NAMES",
    "OUTPUT_TOOLTIPS",
    "OUTPUT_IS_LIST",
)

try:  # ComfyUI >= 0.3 ships the V3 node API.
    from comfy_api.internal import _ComfyNodeInternal as _V3_BASE
except Exception:  # pragma: no cover - depends on the host installation
    _V3_BASE = None

try:  # Only used to recognise blocked results; optional.
    from comfy_execution.graph_utils import ExecutionBlocker as _ExecutionBlocker
except Exception:  # pragma: no cover - depends on the host installation
    _ExecutionBlocker = None


@dataclass(frozen=True)
class ExtraOutput:
    """A value output that is appended to a node."""

    input_name: str
    output_type: str
    tooltip: str
    is_list: bool
    output_name: str = ""

    def named(self, output_name: str) -> "ExtraOutput":
        return ExtraOutput(
            input_name=self.input_name,
            output_type=self.output_type,
            tooltip=self.tooltip,
            is_list=self.is_list,
            output_name=output_name,
        )


# ---------------------------------------------------------------------------
# Input inspection
# ---------------------------------------------------------------------------


def _input_spec_type(spec: Any) -> tuple[Any, dict]:
    """Normalise an ``INPUT_TYPES`` entry to ``(type, options)``."""

    if isinstance(spec, str):
        return spec, {}
    if isinstance(spec, (tuple, list)) and spec:
        input_type = spec[0]
        options = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
        return input_type, options
    return None, {}


def _combo_base_type(options: Iterable[Any]) -> str:
    """Pick the primitive type that best describes a combo's values."""

    values = [option for option in options if option is not None]
    if values and all(isinstance(option, bool) for option in values):
        return "BOOLEAN"
    if values and all(
        isinstance(option, int) and not isinstance(option, bool) for option in values
    ):
        return "INT"
    if values and all(
        isinstance(option, (int, float)) and not isinstance(option, bool)
        for option in values
    ):
        return "FLOAT"
    return "STRING"


def resolve_output_type(
    input_type: Any, options: dict, config: OutputValuesConfig
) -> str | None:
    """Return the socket type for a widget input, or ``None`` to skip it."""

    if isinstance(input_type, (list, tuple)):
        base = _combo_base_type(input_type)
        if COMBO_TYPE not in config.types and base not in config.types:
            return None
        return combo_value(base)

    if input_type == COMBO_TYPE:
        raw_options = options.get("options")
        base = _combo_base_type(
            raw_options if isinstance(raw_options, (list, tuple)) else ()
        )
        if COMBO_TYPE not in config.types and base not in config.types:
            return None
        return combo_value(base)

    if input_type in PRIMITIVE_TYPES:
        return input_type if input_type in config.types else None

    return None


def iter_extras(
    cls: type, config: OutputValuesConfig
) -> list[ExtraOutput]:
    """List every widget input of ``cls`` that should become a value output."""

    try:
        inputs = cls.INPUT_TYPES()
    except Exception:
        LOG.debug(
            "Output Values: INPUT_TYPES() failed for %s",
            getattr(cls, "__name__", cls),
            exc_info=True,
        )
        return []
    if not isinstance(inputs, dict):
        return []

    is_list = bool(getattr(cls, "INPUT_IS_LIST", False))
    extras: list[ExtraOutput] = []
    seen: set[str] = set()

    for section in ("required", "optional"):
        section_inputs = inputs.get(section)
        if not isinstance(section_inputs, dict):
            continue
        for input_name, spec in section_inputs.items():
            input_type, options = _input_spec_type(spec)
            if input_type is None:
                continue
            if options.get("rawLink"):
                # ``rawLink`` inputs receive the link itself; echoing it as a
                # value would be misleading.
                continue
            if input_name in seen:
                continue
            output_type = resolve_output_type(input_type, options, config)
            if output_type is None:
                continue
            seen.add(input_name)
            extras.append(
                ExtraOutput(
                    input_name=input_name,
                    output_type=output_type,
                    tooltip=f"Value of the '{input_name}' input.",
                    is_list=is_list,
                    output_name=input_name,
                )
            )
    return extras


# ---------------------------------------------------------------------------
# Helpers shared by the V1 and V3 patchers
# ---------------------------------------------------------------------------


def _original_attr(cls: type, name: str) -> Any:
    """Read an attribute without seeing another class's patched value.

    A subclass can override ``RETURN_TYPES`` while inheriting ``RETURN_NAMES``
    and ``OUTPUT_TOOLTIPS``.  Once a parent has been patched, a normal
    ``getattr`` on that subclass returns the parent's *extended* metadata.
    Walking the MRO and using the snapshot saved by each patched class avoids
    mixing those two generations of metadata.
    """

    for klass in cls.__mro__:
        namespace = klass.__dict__
        if namespace.get(_PATCHED_FLAG):
            original = namespace.get(_ORIGINAL_METADATA_FLAG)
            if original is not None:
                value = original.get(name, _MISSING)
                if value is not _MISSING:
                    return value
            # Do not leak a patched attribute from a class for which no
            # snapshot is available.  Continue looking for an unpatched base.
            continue
        if name in namespace:
            return namespace[name]
    return _MISSING


def _fit_metadata(
    values: Iterable[Any], length: int, default: Any
) -> tuple[Any, ...]:
    """Make inherited output metadata line up with the original output types."""

    result = list(values)[:length]
    result.extend(default for _ in range(length - len(result)))
    return tuple(result)


def _fit_names(names: Iterable[Any], types: Sequence[Any]) -> tuple[str, ...]:
    """Fit inherited output names to types, padding missing names by type."""

    result = [str(name) for name in names][: len(types)]
    result.extend(str(name) for name in types[len(result) :])
    return tuple(result)


def _is_v3(cls: type) -> bool:
    if _V3_BASE is not None:
        return issubclass(cls, _V3_BASE)
    # Fallback for installs without ``comfy_api``: the V3 base class is the only
    # thing that defines both of these classmethods.
    return hasattr(cls, "GET_NODE_INFO_V1") and hasattr(cls, "EXECUTE_NORMALIZED")


def _unique_name(name: str, used: set[str]) -> str:
    candidate = name
    counter = 2
    while candidate in used:
        candidate = f"{name}_{counter}"
        counter += 1
    return candidate


def _is_execution_blocker(value: Any) -> bool:
    if _ExecutionBlocker is not None:
        return isinstance(value, _ExecutionBlocker)
    return type(value).__name__ == "ExecutionBlocker"


def _mark_wrapper(wrapper: Callable[..., Any], original: Any) -> Callable[..., Any]:
    wrapper.__output_values__ = True  # type: ignore[attr-defined]
    wrapper.__output_values_original__ = original  # type: ignore[attr-defined]
    return wrapper


def _is_own_wrapper(func: Any) -> bool:
    return bool(getattr(func, "__output_values__", False))


def _find_v1_function(cls: type, function_name: str) -> tuple[Any, type] | tuple[None, None]:
    """Find the descriptor backing ``FUNCTION``, skipping our own wrappers."""

    for klass in cls.__mro__:
        if function_name not in klass.__dict__:
            continue
        descriptor = klass.__dict__[function_name]
        func = getattr(descriptor, "__func__", descriptor)
        if _is_own_wrapper(func):
            original = getattr(func, "__output_values_original__", None)
            if original is None:
                return None, None
            return original, klass
        return descriptor, klass
    return None, None


def _find_base_method(cls: type, name: str) -> Callable[..., Any] | None:
    """Find the classmethod backing ``name`` on a V3 node, skipping wrappers."""

    for klass in cls.__mro__:
        raw = klass.__dict__.get(name)
        if raw is None:
            continue
        func = getattr(raw, "__func__", None)
        if func is None:
            continue
        if _is_own_wrapper(func):
            original = getattr(func, "__output_values_original__", None)
            return original
        if _V3_BASE is not None and klass is _V3_BASE:
            # ``_ComfyNodeInternal`` only defines a placeholder.
            continue
        if func.__qualname__.startswith("_ComfyNodeInternal."):
            continue
        return func
    return None


# ---------------------------------------------------------------------------
# V1 (legacy) nodes
# ---------------------------------------------------------------------------


def _append_v1_result(result: Any, keys: Sequence[str], kwargs: dict) -> Any:
    if _is_execution_blocker(result):
        return result

    extra = tuple(kwargs.get(key) for key in keys)

    if isinstance(result, dict):
        if "result" in result:
            inner = result["result"]
            if _is_execution_blocker(inner):
                return result
            if isinstance(inner, tuple):
                result["result"] = inner + extra
            elif isinstance(inner, list):
                result["result"] = tuple(inner) + extra
            elif inner is None and extra:
                result["result"] = extra
        return result

    if result is None:
        return extra
    if isinstance(result, tuple):
        return result + extra
    if isinstance(result, list):
        return tuple(result) + extra
    return (result,) + extra


def _make_v1_wrapper(function: Callable[..., Any], keys: Sequence[str]) -> Callable[..., Any]:
    if inspect.iscoroutinefunction(function):

        @functools.wraps(function)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            result = await function(*args, **kwargs)
            return _append_v1_result(result, keys, kwargs)

    else:

        @functools.wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            result = function(*args, **kwargs)
            return _append_v1_result(result, keys, kwargs)

    return _mark_wrapper(wrapper, function)


def _wrap_v1_function(cls: type, keys: Sequence[str]) -> bool:
    function_name = getattr(cls, "FUNCTION", None)
    if not isinstance(function_name, str) or not function_name:
        return False

    descriptor, _owner = _find_v1_function(cls, function_name)
    if descriptor is None:
        return False

    if isinstance(descriptor, (staticmethod, classmethod)):
        function = descriptor.__func__
    elif inspect.isfunction(descriptor):
        function = descriptor
    else:
        return False

    wrapper = _make_v1_wrapper(function, keys)
    # Remember the original descriptor (not just the function) so that a
    # subclass which shares ``FUNCTION`` can still be patched correctly.
    wrapper.__output_values_original__ = descriptor  # type: ignore[attr-defined]
    if isinstance(descriptor, staticmethod):
        setattr(cls, function_name, staticmethod(wrapper))
    elif isinstance(descriptor, classmethod):
        setattr(cls, function_name, classmethod(wrapper))
    else:
        setattr(cls, function_name, wrapper)
    return True


def patch_v1_node(cls: type, extras: Sequence[ExtraOutput]) -> bool:
    """Append value outputs to a legacy node class.

    Read all metadata through :func:`_original_attr`.  In particular, a child
    may have its own ``RETURN_TYPES`` but inherit a parent's already patched
    ``RETURN_NAMES`` and ``OUTPUT_TOOLTIPS``.  Using ordinary ``getattr`` for
    those attributes produces different lengths and shifts every later value.
    """

    original_metadata = {
        key: _original_attr(cls, key) for key in _V1_METADATA_KEYS
    }
    # Save the effective pre-patch values for subclasses patched later.  The
    # snapshot includes inherited values, not just attributes in cls.__dict__.
    setattr(cls, _ORIGINAL_METADATA_FLAG, original_metadata)

    types_value = original_metadata["RETURN_TYPES"]
    existing_types = (
        tuple(types_value)
        if types_value is not _MISSING and types_value is not None
        else ()
    )

    names_value = original_metadata["RETURN_NAMES"]
    if names_value is _MISSING or names_value is None:
        existing_names = tuple(str(name) for name in existing_types)
    else:
        existing_names = _fit_names(names_value, existing_types)

    tooltips_value = original_metadata["OUTPUT_TOOLTIPS"]
    if tooltips_value is _MISSING or tooltips_value is None:
        existing_tooltips = (None,) * len(existing_types)
    else:
        existing_tooltips = _fit_metadata(
            tooltips_value, len(existing_types), None
        )

    list_value = original_metadata["OUTPUT_IS_LIST"]
    if list_value is _MISSING or list_value is None:
        existing_is_list = (False,) * len(existing_types)
    else:
        existing_is_list = _fit_metadata(list_value, len(existing_types), False)

    used = set(existing_names)
    named_extras = []
    for extra in extras:
        name = _unique_name(extra.input_name, used)
        used.add(name)
        named_extras.append(extra.named(name))

    cls.RETURN_TYPES = existing_types + tuple(extra.output_type for extra in extras)
    cls.RETURN_NAMES = existing_names + tuple(
        extra.output_name for extra in named_extras
    )

    # Preserve ComfyUI's optional-attribute behaviour, but do not leave an
    # inherited patched attribute in place when the child needs its own copy.
    if (
        getattr(cls, "OUTPUT_TOOLTIPS", None) is not None
        or tooltips_value is not _MISSING
    ):
        cls.OUTPUT_TOOLTIPS = existing_tooltips + tuple(
            extra.tooltip for extra in extras
        )
    if (
        getattr(cls, "OUTPUT_IS_LIST", None) is not None
        or list_value is not _MISSING
    ):
        cls.OUTPUT_IS_LIST = existing_is_list + tuple(
            extra.is_list for extra in extras
        )
    elif any(extra.is_list for extra in extras):
        # ``INPUT_IS_LIST`` nodes receive lists, so the echoed values are lists
        # too and must be flagged as such, even when the node did not declare
        # ``OUTPUT_IS_LIST`` itself.
        cls.OUTPUT_IS_LIST = (False,) * len(existing_types) + tuple(
            extra.is_list for extra in extras
        )

    return _wrap_v1_function(cls, [extra.input_name for extra in extras])


# ---------------------------------------------------------------------------
# V3 (comfy_api) nodes
# ---------------------------------------------------------------------------


def _append_v3_result(result: Any, keys: Sequence[str], kwargs: dict) -> Any:
    if result is None:
        return result
    if getattr(result, "expand", None) is not None:
        return result
    if getattr(result, "block_execution", None) is not None:
        return result

    values = getattr(result, "result", None)
    extra = tuple(kwargs.get(key) for key in keys)
    args = extra if values is None else tuple(values) + extra

    try:
        return type(result)(
            *args,
            ui=getattr(result, "ui", None),
            expand=getattr(result, "expand", None),
            block_execution=getattr(result, "block_execution", None),
        )
    except TypeError:
        # A custom NodeOutput subclass with a different constructor.
        return type(result)(*args)


def _make_v3_wrapper(function: Callable[..., Any], keys: Sequence[str]) -> Callable[..., Any]:
    if inspect.iscoroutinefunction(function):

        @functools.wraps(function)
        async def wrapper(cls: type, *args: Any, **kwargs: Any) -> Any:
            result = await function(cls, *args, **kwargs)
            return _append_v3_result(result, keys, kwargs)

    else:

        @functools.wraps(function)
        def wrapper(cls: type, *args: Any, **kwargs: Any) -> Any:
            result = function(cls, *args, **kwargs)
            return _append_v3_result(result, keys, kwargs)

    return _mark_wrapper(wrapper, function)


def _wrap_v3_execute(cls: type, keys: Sequence[str]) -> bool:
    patched = False
    for method_name in ("EXECUTE_NORMALIZED", "EXECUTE_NORMALIZED_ASYNC"):
        function = _find_base_method(cls, method_name)
        if function is None:
            continue
        wrapper = _make_v3_wrapper(function, keys)
        setattr(cls, method_name, classmethod(wrapper))
        patched = True
    return patched


def _append_v3_info(info: Any, cls: type) -> Any:
    extras = cls.__dict__.get("_output_values_extras")
    if not extras or not isinstance(info, dict):
        return info

    output = info.get("output")
    if isinstance(output, list):
        output.extend(extra.output_type for extra in extras)

    names = info.get("output_name")
    if isinstance(names, list):
        names.extend(extra.output_name for extra in extras)

    is_list = info.get("output_is_list")
    if isinstance(is_list, list):
        is_list.extend(extra.is_list for extra in extras)

    tooltips = info.get("output_tooltips")
    if isinstance(tooltips, list):
        tooltips.extend(extra.tooltip for extra in extras)

    matchtypes = info.get("output_matchtypes")
    if isinstance(matchtypes, list):
        matchtypes.extend(None for _ in extras)

    return info


def _wrap_v3_info(cls: type) -> bool:
    base = _find_base_method(cls, "GET_NODE_INFO_V1")
    if base is None:
        return False

    def wrapper(node_class: type) -> Any:
        info = base(node_class)
        return _append_v3_info(info, node_class)

    setattr(cls, "GET_NODE_INFO_V1", classmethod(_mark_wrapper(wrapper, base)))
    return True


def patch_v3_node(cls: type, extras: Sequence[ExtraOutput]) -> bool:
    """Append value outputs to a V3 (``comfy_api``) node class."""

    # ComfyUI's GET_SCHEMA() only materialises these attributes when
    # ``_RETURN_TYPES is None``.  A subclass of an already patched node can
    # therefore inherit the parent's extended cache.  Clear our own copy first
    # so GET_SCHEMA() derives the outputs from this class's schema instead.
    schema_attrs = (
        "_RETURN_TYPES",
        "_RETURN_NAMES",
        "_OUTPUT_IS_LIST",
        "_OUTPUT_TOOLTIPS",
    )
    previous = {key: cls.__dict__.get(key, _MISSING) for key in schema_attrs}
    try:
        for key in schema_attrs:
            setattr(cls, key, None)
        cls.GET_SCHEMA()
    except Exception:
        for key, value in previous.items():
            if value is _MISSING:
                if key in cls.__dict__:
                    delattr(cls, key)
            else:
                setattr(cls, key, value)
        LOG.exception(
            "Output Values: could not read the schema of %s",
            getattr(cls, "__name__", cls),
        )
        return False

    # Read only this class's materialised values; getattr could still find a
    # patched parent if a custom GET_SCHEMA implementation is incomplete.
    types_value = cls.__dict__.get("_RETURN_TYPES")
    existing_types = list(types_value or ())
    names_value = cls.__dict__.get("_RETURN_NAMES")
    if names_value is None:
        existing_names = [str(name) for name in existing_types]
    else:
        existing_names = list(_fit_names(names_value, existing_types))
    is_list_value = cls.__dict__.get("_OUTPUT_IS_LIST")
    existing_is_list = list(
        _fit_metadata(is_list_value or (), len(existing_types), False)
    )
    tooltips_value = cls.__dict__.get("_OUTPUT_TOOLTIPS")
    existing_tooltips = list(
        _fit_metadata(tooltips_value or (), len(existing_types), None)
    )

    used = set(existing_names)
    named_extras = []
    for extra in extras:
        name = _unique_name(extra.input_name, used)
        used.add(name)
        named_extras.append(extra.named(name))

    cls._RETURN_TYPES = existing_types + [extra.output_type for extra in extras]
    cls._RETURN_NAMES = existing_names + [extra.output_name for extra in named_extras]
    cls._OUTPUT_IS_LIST = existing_is_list + [extra.is_list for extra in extras]
    cls._OUTPUT_TOOLTIPS = existing_tooltips + [extra.tooltip for extra in extras]
    # ``GET_NODE_INFO_V1`` rebuilds its payload from the schema on every call,
    # so the extra outputs are stored on the class and appended by the wrapper.
    cls._output_values_extras = named_extras

    patched_info = _wrap_v3_info(cls)
    patched_execute = _wrap_v3_execute(cls, [extra.input_name for extra in extras])
    return patched_info or patched_execute


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def patch_node_class(name: str, cls: Any, config: OutputValuesConfig) -> bool:
    """Add value outputs to a single node class if it has not been patched yet."""

    if not isinstance(cls, type) or not config.enabled:
        return False
    if not config.allows_node(name):
        return False
    if cls.__dict__.get(_PATCHED_FLAG):
        return False

    extras = iter_extras(cls, config)
    if not extras:
        return False

    try:
        if _is_v3(cls):
            patched = patch_v3_node(cls, extras)
        else:
            patched = patch_v1_node(cls, extras)
    except Exception:
        LOG.exception("Output Values: failed to patch %s", name)
        return False

    if patched:
        setattr(cls, _PATCHED_FLAG, True)
        LOG.debug(
            "Output Values: added %d value output(s) to %s (%s)",
            len(extras),
            name,
            ", ".join(extra.input_name for extra in extras),
        )
    return patched


def patch_all(
    config: OutputValuesConfig | None = None,
    mappings: Any = None,
) -> int:
    """Patch every node class currently registered in ``NODE_CLASS_MAPPINGS``."""

    if config is None:
        from .config import load_config

        config = load_config()
    if mappings is None:
        try:
            import nodes
        except Exception:
            LOG.debug("Output Values: ComfyUI's nodes module is not available")
            return 0
        mappings = nodes.NODE_CLASS_MAPPINGS

    patched = 0
    for name, cls in list(mappings.items()):
        try:
            if patch_node_class(name, cls, config):
                patched += 1
        except Exception:
            LOG.exception("Output Values: failed to patch %s", name)

    LOG.info("Output Values: added value outputs to %d node class(es)", patched)
    return patched


def install_late_load_hook(
    config: OutputValuesConfig | None = None,
    nodes_module: Any = None,
) -> bool:
    """Patch custom nodes that are loaded *after* this extension.

    ComfyUI loads custom node folders alphabetically, so anything that sorts
    after this package is imported later.  Wrapping ``nodes.load_custom_node``
    guarantees that those nodes receive value outputs too.
    """

    if config is None:
        from .config import load_config

        config = load_config()
    if nodes_module is None:
        try:
            import nodes as nodes_module  # type: ignore[no-redef]
        except Exception:
            LOG.debug("Output Values: ComfyUI's nodes module is not available")
            return False

    if getattr(nodes_module, _HOOK_FLAG, False):
        return False

    original = getattr(nodes_module, "load_custom_node", None)
    if original is None:
        return False

    @functools.wraps(original)
    async def load_custom_node(module_path, ignore=set(), module_parent="custom_nodes"):
        before = set(nodes_module.NODE_CLASS_MAPPINGS)
        result = await original(module_path, ignore, module_parent)
        new_names = [
            name for name in nodes_module.NODE_CLASS_MAPPINGS if name not in before
        ]
        for name in new_names:
            try:
                patch_node_class(name, nodes_module.NODE_CLASS_MAPPINGS[name], config)
            except Exception:
                LOG.exception("Output Values: failed to patch late-loaded %s", name)
        return result

    nodes_module.load_custom_node = load_custom_node
    setattr(nodes_module, _HOOK_FLAG, True)
    return True
