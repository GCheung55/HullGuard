"""Shared test helpers, factories, and path constants for the HullGuard test suite."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import pytest

from hullguard import LayerStats

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def make_layer(
    index: int,
    *,
    z_height: float | None = None,
    solid_infill_e: float = 0.0,
    total_solid_e: float | None = None,
    sparse_infill_e: float = 0.0,
    bridge_e: float = 0.0,
    internal_bridge_e: float = 0.0,
    top_surface_e: float = 0.0,
) -> LayerStats:
    """Build a LayerStats instance with standard defaults for unit tests."""
    return LayerStats(
        index=index,
        z_height=z_height if z_height is not None else round((index + 1) * 0.2, 4),
        layer_height=0.2,
        solid_infill_e=solid_infill_e,
        total_solid_e=solid_infill_e if total_solid_e is None else total_solid_e,
        sparse_infill_e=sparse_infill_e,
        bridge_e=bridge_e,
        internal_bridge_e=internal_bridge_e,
        top_surface_e=top_surface_e,
    )


def load_script_module(module_name: str, relative_path: str | Path) -> ModuleType:
    """Load a fresh module from a repository script path for isolated testing."""
    script_path = REPO_ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@dataclass
class PathOpenCounter:
    """Mutable counter tracking how many times a target path was opened."""

    count: int = 0


@contextmanager
def count_path_opens(monkeypatch: pytest.MonkeyPatch, target: Path) -> Iterator[PathOpenCounter]:
    """Patch ``Path.open`` to count opens of ``target`` and restore it on exit."""
    counter = PathOpenCounter()
    orig_open = Path.open

    def counting_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self == target:
            counter.count += 1
        return orig_open(self, *args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(Path, "open", counting_open)
        yield counter


class SkipPathFixtures(NamedTuple):
    """Shared synthetic files that exercise early-skip paths."""

    layerless: Path
    m200: Path
    bgcode: Path


def make_skip_path_fixtures(tmp_path: Path) -> SkipPathFixtures:
    """Write shared synthetic skip-path fixtures into ``tmp_path``."""
    layerless = tmp_path / "layerless.gcode"
    layerless.write_text("M83\nG1 X10 Y10 E1.0\n", encoding="utf-8")

    m200 = tmp_path / "m200.gcode"
    m200.write_text("M200 D1.75\n;LAYER_CHANGE\nG1 X10 Y10 E1.0\n", encoding="utf-8")

    bgcode = tmp_path / "binary.bgcode"
    bgcode.write_bytes(b"GCDE\x01\x00\x00\x00payload")

    return SkipPathFixtures(layerless=layerless, m200=m200, bgcode=bgcode)
