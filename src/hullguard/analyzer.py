"""Pass-1 streaming G-code analyzer for HullGuard."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from hullguard.config import HullGuardConfig
from hullguard.models import ExtrusionMode, LayerStats, RewriteState
from hullguard.parser import (
    apply_motion_xy,
    is_thumbnail_end_line,
    is_thumbnail_start_line,
    parse_line,
)

_BRIDGE_TYPES: frozenset[str] = frozenset({"bridge", "internal bridge"})
_INTERNAL_BRIDGE_TYPE: str = "internal bridge"
_SPARSE_TYPE: str = "sparse infill"
_TOP_SURFACE_TYPE: str = "top surface"
_MOTION_COMMANDS: frozenset[str] = frozenset({"G0", "G1", "G2", "G3"})
_EXTRUDING_COMMANDS: frozenset[str] = frozenset({"G1", "G2", "G3"})
_ARC_COMMANDS: frozenset[str] = frozenset({"G2", "G3"})


def weighted_median(samples: Sequence[tuple[float, float]]) -> float | None:
    """Compute the deterministic weight-ordered median over `(value, weight)` pairs."""
    valid = [(val, weight) for val, weight in samples if weight > 0.0]
    if not valid:
        return None

    valid.sort(key=lambda item: item[0])
    total_weight = sum(weight for _, weight in valid)
    threshold = 0.5 * total_weight
    cumulative = 0.0
    for val, weight in valid:
        cumulative += weight
        if cumulative >= threshold:
            return val
    return valid[-1][0]


@dataclass
class _LayerAccumulator:
    index: int
    z_height: float | None = None
    layer_height: float | None = None
    solid_infill_e: float = 0.0
    total_solid_e: float = 0.0
    sparse_infill_e: float = 0.0
    bridge_e: float = 0.0
    internal_bridge_e: float = 0.0
    top_surface_e: float = 0.0
    outer_wall_samples: list[tuple[float, float]] = field(default_factory=list)

    def to_stats(self) -> LayerStats:
        return LayerStats(
            index=self.index,
            z_height=self.z_height,
            layer_height=self.layer_height,
            solid_infill_e=self.solid_infill_e,
            total_solid_e=self.total_solid_e,
            sparse_infill_e=self.sparse_infill_e,
            bridge_e=self.bridge_e,
            outer_wall_nominal_f=weighted_median(self.outer_wall_samples),
            internal_bridge_e=self.internal_bridge_e,
            top_surface_e=self.top_surface_e,
        )


def analyze_stream(
    lines: Iterable[str], cfg: HullGuardConfig
) -> tuple[list[LayerStats], str | None]:
    """Stream G-code lines in Pass 1 to collect per-layer extrusion and speed statistics.

    Returns `(layer_stats, skip_reason)`. If `M200` volumetric extrusion (`D > 0`)
    is detected, aborts early and returns `([], "Volumetric extrusion (M200) is unsupported")`.
    """
    state = RewriteState()
    stats: list[LayerStats] = []
    current_layer: _LayerAccumulator | None = None
    layer_idx = -1
    in_thumbnail = False

    target_solid_set = {t.casefold() for t in cfg.target_solid_types}
    excluded_surface_set = {t.casefold() for t in cfg.excluded_surface_types}
    # Bridge types are excluded from total_solid_e so co-located sparse+bridge layers
    # on sloped decks do not mask the subsequent Internal solid infill jump.
    total_solid_set = target_solid_set | excluded_surface_set
    outer_wall_set = {t.casefold() for t in cfg.outer_wall_types}

    for line_num, raw_line in enumerate(lines):
        if line_num == 0 and raw_line.startswith("\ufeff"):
            raw_line = raw_line[1:]

        if in_thumbnail:
            if is_thumbnail_end_line(raw_line):
                in_thumbnail = False
            continue
        if is_thumbnail_start_line(raw_line):
            in_thumbnail = True
            continue

        parsed = parse_line(raw_line)

        if parsed.is_layer_change:
            if current_layer is not None:
                stats.append(current_layer.to_stats())
            layer_idx += 1
            current_layer = _LayerAccumulator(index=layer_idx)
            state.current_type = ""
            state.in_wipe = False
            continue

        if parsed.command is None:
            if current_layer is not None:
                if parsed.z_height is not None:
                    current_layer.z_height = parsed.z_height
                if parsed.layer_height is not None:
                    current_layer.layer_height = parsed.layer_height
                if parsed.feature_type is not None:
                    state.current_type = parsed.feature_type.casefold()
                    state.in_wipe = False
                elif parsed.is_wipe_start:
                    state.in_wipe = True
                elif parsed.is_wipe_end:
                    state.in_wipe = False
                elif parsed.is_boundary_reset:
                    state.current_type = ""
                    state.in_wipe = False
            continue

        cmd = parsed.command
        params = parsed.params

        if cmd == "M82":
            state.extrusion_mode = ExtrusionMode.ABSOLUTE
            state.explicit_e_mode = True
        elif cmd == "M83":
            state.extrusion_mode = ExtrusionMode.RELATIVE
            state.explicit_e_mode = True
        elif cmd == "G90":
            state.xyz_relative = False
            if not state.explicit_e_mode:
                state.extrusion_mode = ExtrusionMode.ABSOLUTE
        elif cmd == "G91":
            state.xyz_relative = True
            if not state.explicit_e_mode:
                state.extrusion_mode = ExtrusionMode.RELATIVE
        elif cmd == "M200":
            if params.get("D", 0.0) > 0.0:
                return ([], "Volumetric extrusion (M200) is unsupported")
        elif cmd == "G92":
            if "E" in params:
                e_reset = params["E"]
                state.in_e = e_reset
                state.out_e = e_reset
                state.needs_m82_resync = False
            if "X" in params:
                state.cur_x = params["X"]
            if "Y" in params:
                state.cur_y = params["Y"]
        elif cmd in _MOTION_COMMANDS:
            if "F" in params:
                state.intended_modal_f = params["F"]

            has_e = "E" in params
            delta_e = 0.0
            if has_e:
                e_val = params["E"]
                if state.extrusion_mode is ExtrusionMode.RELATIVE:
                    delta_e = e_val
                    state.in_e += e_val
                else:
                    delta_e = e_val - state.in_e
                    state.in_e = e_val

            has_xy_disp = apply_motion_xy(state, params)
            is_arc = cmd in _ARC_COMMANDS and (
                "I" in params or "J" in params or "R" in params
            )
            is_extruding_xy = (
                cmd in _EXTRUDING_COMMANDS
                and has_e
                and delta_e > 0.0
                and (is_arc or has_xy_disp)
            )

            if current_layer is not None and is_extruding_xy and not state.in_wipe:
                ctype = state.current_type
                if ctype in target_solid_set and ctype not in excluded_surface_set:
                    current_layer.solid_infill_e += delta_e
                if ctype in total_solid_set:
                    current_layer.total_solid_e += delta_e
                if ctype == _SPARSE_TYPE:
                    current_layer.sparse_infill_e += delta_e
                if ctype in _BRIDGE_TYPES:
                    current_layer.bridge_e += delta_e
                if ctype == _INTERNAL_BRIDGE_TYPE:
                    current_layer.internal_bridge_e += delta_e
                if ctype == _TOP_SURFACE_TYPE:
                    current_layer.top_surface_e += delta_e
                if ctype in outer_wall_set and state.intended_modal_f is not None:
                    current_layer.outer_wall_samples.append(
                        (state.intended_modal_f, delta_e)
                    )

    if current_layer is not None:
        stats.append(current_layer.to_stats())

    return (stats, None)
