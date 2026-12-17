"""Shared test helpers."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
for _path in (ROOT, TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from output_values import OutputValuesConfig  # noqa: E402


@pytest.fixture
def config() -> OutputValuesConfig:
    return OutputValuesConfig()
