"""Shared test helpers, factories, and path constants for the HullGuard test suite."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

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
