"""Pass-1 streaming G-code analyzer for HullGuard."""

from __future__ import annotations

import io
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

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

_BINARY_SKIP_REASON = "Binary G-code (.bgcode) is unsupported"
_SENTINEL_SKIP_REASON = "Already processed by HullGuard"
_M200_SKIP_REASON = "Volumetric extrusion (M200) is unsupported"


@dataclass(frozen=True)
class StreamAnalysis:
    """Result of single-pass Pass-1 stream analysis including preflight header metadata."""

    stats: list[LayerStats]
    skip_reason: str | None
    has_sentinel: bool
    line_ending: str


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

    def to_stats(self) -> LayerStats:
        return LayerStats(
            index=self.index,
            z_height=self.z_height,
            layer_height=self.layer_height,
            solid_infill_e=self.solid_infill_e,
            total_solid_e=self.total_solid_e,
            sparse_infill_e=self.sparse_infill_e,
            bridge_e=self.bridge_e,
            internal_bridge_e=self.internal_bridge_e,
            top_surface_e=self.top_surface_e,
        )


def analyze_stream_with_header(
    lines: Iterable[str],
    cfg: HullGuardConfig,
    *,
    stop_on_sentinel: bool = False,
) -> StreamAnalysis:
    """Stream G-code lines in Pass 1, collecting header metadata and per-layer stats.

    Detects line endings from the first line ending in the stream and detects the
    `; HULLGUARD_APPLIED` sentinel only before the first layer change marker and
    outside thumbnail blocks. When `stop_on_sentinel=True`, aborts immediately on a
    header sentinel; an `M200` volumetric extrusion (`D > 0`) encountered before
    layer 0 is deferred until the first layer change or EOF so a header sentinel
    appearing later still takes precedence.
    """
    state = RewriteState()
    stats: list[LayerStats] = []
    current_layer: _LayerAccumulator | None = None
    layer_idx = -1
    in_thumbnail = False
    has_sentinel = False
    line_ending: str | None = None
    deferred_m200_reason: str | None = None

    target_solid_set = {t.casefold() for t in cfg.target_solid_types}
    excluded_surface_set = {t.casefold() for t in cfg.excluded_surface_types}
    # Bridge types are excluded from total_solid_e so co-located sparse+bridge layers
    # on sloped decks do not mask the subsequent Internal solid infill jump.
    total_solid_set = target_solid_set | excluded_surface_set

    for line_num, raw_line in enumerate(lines):
        if line_ending is None:
            if raw_line.endswith("\r\n"):
                line_ending = "\r\n"
            elif raw_line.endswith("\n"):
                line_ending = "\n"

        if line_num == 0 and raw_line.startswith("\ufeff"):
            raw_line = raw_line[1:]

        if in_thumbnail:
            if is_thumbnail_end_line(raw_line):
                in_thumbnail = False
            continue
        if (
            raw_line
            and (raw_line[0] == ";" or raw_line[0].isspace())
            and is_thumbnail_start_line(raw_line)
        ):
            in_thumbnail = True
            continue

        parsed = parse_line(raw_line)

        if parsed.is_layer_change:
            if deferred_m200_reason is not None:
                return StreamAnalysis(
                    stats=[],
                    skip_reason=deferred_m200_reason,
                    has_sentinel=has_sentinel,
                    line_ending=line_ending or "\n",
                )
            if current_layer is not None:
                stats.append(current_layer.to_stats())
            layer_idx += 1
            current_layer = _LayerAccumulator(index=layer_idx)
            state.current_type = ""
            state.in_wipe = False
            continue

        if parsed.command is None:
            if current_layer is None:
                if parsed.is_sentinel:
                    has_sentinel = True
                    if stop_on_sentinel:
                        return StreamAnalysis(
                            stats=[],
                            skip_reason=_SENTINEL_SKIP_REASON,
                            has_sentinel=True,
                            line_ending=line_ending or "\n",
                        )
            else:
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
                if current_layer is None:
                    deferred_m200_reason = _M200_SKIP_REASON
                else:
                    return StreamAnalysis(
                        stats=[],
                        skip_reason=_M200_SKIP_REASON,
                        has_sentinel=has_sentinel,
                        line_ending=line_ending or "\n",
                    )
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
            is_arc = cmd in _ARC_COMMANDS and ("I" in params or "J" in params or "R" in params)
            is_extruding_xy = (
                cmd in _EXTRUDING_COMMANDS and has_e and delta_e > 0.0 and (is_arc or has_xy_disp)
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

    if deferred_m200_reason is not None:
        return StreamAnalysis(
            stats=[],
            skip_reason=deferred_m200_reason,
            has_sentinel=has_sentinel,
            line_ending=line_ending or "\n",
        )

    if current_layer is not None:
        stats.append(current_layer.to_stats())

    return StreamAnalysis(
        stats=stats,
        skip_reason=None,
        has_sentinel=has_sentinel,
        line_ending=line_ending or "\n",
    )


def analyze_file_pass1(
    path: Path,
    cfg: HullGuardConfig,
    *,
    stop_on_sentinel: bool = False,
) -> StreamAnalysis:
    """Open a G-code file once for binary detection, preflight checks, and Pass-1 analysis."""
    with path.open("rb") as bin_fh:
        header_bytes = bin_fh.read(4)
        if header_bytes.startswith(b"GCDE") or b"\x00" in header_bytes:
            return StreamAnalysis(
                stats=[],
                skip_reason=_BINARY_SKIP_REASON,
                has_sentinel=False,
                line_ending="\n",
            )
        bin_fh.seek(0)
        with io.TextIOWrapper(bin_fh, encoding="utf-8-sig", newline="") as text_fh:
            return analyze_stream_with_header(text_fh, cfg, stop_on_sentinel=stop_on_sentinel)


def analyze_stream(
    lines: Iterable[str], cfg: HullGuardConfig
) -> tuple[list[LayerStats], str | None]:
    """Stream G-code lines in Pass 1 to collect per-layer extrusion statistics.

    Returns `(layer_stats, skip_reason)`. If `M200` volumetric extrusion (`D > 0`)
    is detected, aborts early and returns `([], "Volumetric extrusion (M200) is unsupported")`.
    """
    result = analyze_stream_with_header(lines, cfg, stop_on_sentinel=False)
    return (result.stats, result.skip_reason)
