"""Small helper types used by the output-value patcher."""

from __future__ import annotations

from typing import Any


class ComboValue(str):
    """A socket type string that also matches V1 combo option lists.

    The value is serialised as a normal JSON string (``"STRING,COMBO"``), which
    is what the frontend sees.  A comma separated type is a union type in
    ComfyUI, so the frontend happily connects the socket to ``STRING`` inputs
    *and* to ``COMBO`` inputs.

    The backend compares the type of a linked output with the type of the
    target input using ``!=``.  V1 combo inputs are represented by their list
    of options rather than by the string ``"COMBO"``, so a plain string type
    would be rejected when the socket is connected to another node's combo
    input.  This subclass therefore reports equality with any list, which
    makes those links validate while leaving every other comparison untouched.
    """

    __slots__ = ()

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, (list, tuple)):
            return True
        return str.__eq__(self, other)

    def __ne__(self, other: Any) -> bool:
        if isinstance(other, (list, tuple)):
            return False
        return str.__ne__(self, other)

    __hash__ = str.__hash__


def combo_value(base: str) -> ComboValue:
    """Build the ``"<base>,COMBO"`` union type for a combo input."""

    return ComboValue(f"{base},COMBO")
