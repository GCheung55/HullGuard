"""Core internal data models for the HullGuard G-code pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ExtrusionMode(Enum):
    """Active extruder coordinate mode."""

    ABSOLUTE = "M82"
    RELATIVE = "M83"


class PipelineStatus(Enum):
    """Outcome of processing a G-code file."""

    APPLIED = "applied"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class LayerStats:
    """Per-layer extrusion and outer-wall feedrate statistics collected in Pass 1."""

    index: int
    z_height: float | None
    layer_height: float | None
    solid_infill_e: float
    total_solid_e: float
    sparse_infill_e: float
    bridge_e: float
    outer_wall_nominal_f: float | None
    internal_bridge_e: float = 0.0
    top_surface_e: float = 0.0


@dataclass
class RewriteState:
    """Mutable G-code interpreter state shared across Pass 1 and Pass 2."""

    extrusion_mode: ExtrusionMode = ExtrusionMode.ABSOLUTE
    explicit_e_mode: bool = False
    xyz_relative: bool = False
    current_type: str = ""
    in_wipe: bool = False
    cur_x: float | None = None
    cur_y: float | None = None
    in_e: float = 0.0
    out_e: float = 0.0
    needs_m82_resync: bool = False
    intended_modal_f: float | None = None
    emitted_modal_f: float | None = None


@dataclass
class RewriteCounters:
    """Mutable counters populated during Pass 2 streaming rewrite."""

    moves_flow_scaled: int = 0
    moves_speed_capped: int = 0
    g92_resyncs_emitted: int = 0


@dataclass(frozen=True)
class PipelineResult:
    """Structured outcome returned by `process_gcode_file()`."""

    status: PipelineStatus
    reason: str
    layers_analyzed: int = 0
    layers_flagged: tuple[int, ...] = ()
    moves_flow_scaled: int = 0
    moves_speed_capped: int = 0
    g92_resyncs_emitted: int = 0
