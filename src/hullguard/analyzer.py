"""Pass-1 streaming G-code analyzer for HullGuard."""

from __future__ import annotations

import io
import math
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from hullguard.config import HullGuardConfig
from hullguard.models import ExtrusionMode, LayerStats
from hullguard.parser import (
    is_thumbnail_end_line,
    is_thumbnail_start_line,
    parse_line,
)
from hullguard.state import MOTION_COMMANDS, GCodeStateMachine

_BRIDGE_TYPES: frozenset[str] = frozenset({"bridge", "internal bridge"})
_INTERNAL_BRIDGE_TYPE: str = "internal bridge"
_SPARSE_TYPE: str = "sparse infill"
_TOP_SURFACE_TYPE: str = "top surface"
_FAST_MOTION_PREFIXES: tuple[str, ...] = (
    "G1 ",
    "G1\t",
    "G0 ",
    "G0\t",
    "G2 ",
    "G2\t",
    "G3 ",
    "G3\t",
)
_FAST_AXES: frozenset[str] = frozenset("XYEFZIJRxyefzijr")
_ARC_AXES: frozenset[str] = frozenset("IJRijr")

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
    uses_absolute_e: bool = True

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
            uses_absolute_e=self.uses_absolute_e,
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
    machine = GCodeStateMachine(track_output_e=False)
    state = machine.state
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

    is_solid_infill = False
    is_total_solid = False
    is_sparse = False
    is_bridge = False
    is_internal_bridge = False
    is_top_surface = False
    track_feature = False
    can_accumulate = False

    _float = float
    _inf = math.inf
    _neg_inf = -math.inf
    _fast_motion_prefixes = _FAST_MOTION_PREFIXES
    _fast_axes = _FAST_AXES
    _arc_axes = _ARC_AXES
    _relative_mode = ExtrusionMode.RELATIVE
    last_f_tok = ""

    cur_x = state.cur_x
    cur_y = state.cur_y
    in_e = state.in_e
    xyz_relative = state.xyz_relative
    is_relative_e = state.extrusion_mode is _relative_mode
    xv = 0.0
    yv = 0.0
    ev = 0.0

    line_iter = iter(lines)
    try:
        first_line = next(line_iter)
    except StopIteration:
        return StreamAnalysis(
            stats=[],
            skip_reason=None,
            has_sentinel=False,
            line_ending="\n",
        )

    if first_line.startswith("\ufeff"):
        first_line = first_line[1:]

    for raw_line in chain((first_line,), line_iter):
        if line_ending is None:
            if raw_line.endswith("\r\n"):
                line_ending = "\r\n"
            elif raw_line.endswith("\n"):
                line_ending = "\n"

        if in_thumbnail:
            if is_thumbnail_end_line(raw_line):
                in_thumbnail = False
            continue

        if raw_line.startswith(_fast_motion_prefixes):
            semi_idx = raw_line.find(";")
            code_slice = raw_line[3:semi_idx] if semi_idx >= 0 else raw_line[3:]
            if "*" not in code_slice:
                cmd_digit = raw_line[1]
                is_g0 = cmd_digit == "0"
                is_arc_cmd = cmd_digit in ("2", "3")
                parts = code_slice.split()
                n_parts = len(parts)
                parsed_fast = False
                parsed_travel = False
                has_arc_param = False
                if (
                    n_parts == 4
                    and parts[0][0] == "X"
                    and parts[1][0] == "Y"
                    and parts[2][0] == "E"
                    and parts[3][0] == "F"
                ):
                    t0, t1, t2, t3 = parts
                    try:
                        xv = _float(t0[1:])
                        yv = _float(t1[1:])
                        ev = _float(t2[1:])
                        if _neg_inf < xv < _inf and _neg_inf < yv < _inf and _neg_inf < ev < _inf:
                            if t3 == last_f_tok:
                                parsed_fast = True
                            else:
                                fv = _float(t3[1:])
                                if _neg_inf < fv < _inf:
                                    last_f_tok = t3
                                    parsed_fast = True
                    except ValueError:
                        pass
                elif n_parts == 3 and parts[0][0] == "X" and parts[1][0] == "Y":
                    p2_axis = parts[2][0]
                    if p2_axis == "E":
                        t0, t1, t2 = parts
                        try:
                            xv = _float(t0[1:])
                            yv = _float(t1[1:])
                            ev = _float(t2[1:])
                            if (
                                _neg_inf < xv < _inf
                                and _neg_inf < yv < _inf
                                and _neg_inf < ev < _inf
                            ):
                                parsed_fast = True
                        except ValueError:
                            pass
                    elif p2_axis == "F":
                        t0, t1, t2 = parts
                        try:
                            xv = _float(t0[1:])
                            yv = _float(t1[1:])
                            if _neg_inf < xv < _inf and _neg_inf < yv < _inf:
                                if t2 == last_f_tok:
                                    parsed_travel = True
                                else:
                                    fv = _float(t2[1:])
                                    if _neg_inf < fv < _inf:
                                        last_f_tok = t2
                                        parsed_travel = True
                        except ValueError:
                            pass
                elif n_parts == 2 and parts[0][0] == "X" and parts[1][0] == "Y":
                    t0, t1 = parts
                    try:
                        xv = _float(t0[1:])
                        yv = _float(t1[1:])
                        if _neg_inf < xv < _inf and _neg_inf < yv < _inf:
                            parsed_travel = True
                    except ValueError:
                        pass
                elif is_arc_cmd:
                    if (
                        n_parts == 6
                        and parts[0][0] == "X"
                        and parts[1][0] == "Y"
                        and parts[2][0] == "I"
                        and parts[3][0] == "J"
                        and parts[4][0] == "E"
                        and parts[5][0] == "F"
                    ):
                        t0, t1, t2, t3, t4, t5 = parts
                        try:
                            xv = _float(t0[1:])
                            yv = _float(t1[1:])
                            iv = _float(t2[1:])
                            jv = _float(t3[1:])
                            ev = _float(t4[1:])
                            if (
                                _neg_inf < xv < _inf
                                and _neg_inf < yv < _inf
                                and _neg_inf < iv < _inf
                                and _neg_inf < jv < _inf
                                and _neg_inf < ev < _inf
                            ):
                                if t5 == last_f_tok:
                                    parsed_fast = True
                                    has_arc_param = True
                                else:
                                    fv = _float(t5[1:])
                                    if _neg_inf < fv < _inf:
                                        last_f_tok = t5
                                        parsed_fast = True
                                        has_arc_param = True
                        except ValueError:
                            pass
                    elif n_parts == 5 and parts[0][0] == "X" and parts[1][0] == "Y":
                        p2_axis = parts[2][0]
                        if p2_axis == "I" and parts[3][0] == "J" and parts[4][0] == "E":
                            t0, t1, t2, t3, t4 = parts
                            try:
                                xv = _float(t0[1:])
                                yv = _float(t1[1:])
                                iv = _float(t2[1:])
                                jv = _float(t3[1:])
                                ev = _float(t4[1:])
                                if (
                                    _neg_inf < xv < _inf
                                    and _neg_inf < yv < _inf
                                    and _neg_inf < iv < _inf
                                    and _neg_inf < jv < _inf
                                    and _neg_inf < ev < _inf
                                ):
                                    parsed_fast = True
                                    has_arc_param = True
                            except ValueError:
                                pass
                        elif p2_axis == "R" and parts[3][0] == "E" and parts[4][0] == "F":
                            t0, t1, t2, t3, t4 = parts
                            try:
                                xv = _float(t0[1:])
                                yv = _float(t1[1:])
                                rv = _float(t2[1:])
                                ev = _float(t3[1:])
                                if (
                                    _neg_inf < xv < _inf
                                    and _neg_inf < yv < _inf
                                    and _neg_inf < rv < _inf
                                    and _neg_inf < ev < _inf
                                ):
                                    if t4 == last_f_tok:
                                        parsed_fast = True
                                        has_arc_param = True
                                    else:
                                        fv = _float(t4[1:])
                                        if _neg_inf < fv < _inf:
                                            last_f_tok = t4
                                            parsed_fast = True
                                            has_arc_param = True
                            except ValueError:
                                pass
                    elif (
                        n_parts == 4
                        and parts[0][0] == "X"
                        and parts[1][0] == "Y"
                        and parts[2][0] == "R"
                        and parts[3][0] == "E"
                    ):
                        t0, t1, t2, t3 = parts
                        try:
                            xv = _float(t0[1:])
                            yv = _float(t1[1:])
                            rv = _float(t2[1:])
                            ev = _float(t3[1:])
                            if (
                                _neg_inf < xv < _inf
                                and _neg_inf < yv < _inf
                                and _neg_inf < rv < _inf
                                and _neg_inf < ev < _inf
                            ):
                                parsed_fast = True
                                has_arc_param = True
                        except ValueError:
                            pass

                if parsed_travel:
                    if xyz_relative:
                        cur_x = (0.0 if cur_x is None else cur_x) + xv
                        cur_y = (0.0 if cur_y is None else cur_y) + yv
                    else:
                        cur_x = xv
                        cur_y = yv
                    continue

                if parsed_fast:
                    if xyz_relative:
                        has_xy_disp = xv != 0.0 or yv != 0.0
                        cur_x = (0.0 if cur_x is None else cur_x) + xv
                        cur_y = (0.0 if cur_y is None else cur_y) + yv
                    else:
                        has_xy_disp = xv != cur_x or yv != cur_y
                        cur_x = xv
                        cur_y = yv
                    if is_relative_e:
                        delta_e = ev
                        in_e += ev
                    else:
                        delta_e = ev - in_e
                        in_e = ev
                else:
                    x_val: float | None = None
                    y_val: float | None = None
                    e_val: float | None = None
                    for tok in parts:
                        if tok == last_f_tok:
                            continue
                        if len(tok) < 2:
                            raise ValueError(
                                f"Malformed G-code parameter token {tok!r} in line: {raw_line!r}"
                            )
                        axis = tok[0]
                        if axis not in _fast_axes and not axis.isalpha():
                            raise ValueError(
                                f"Malformed G-code parameter token {tok!r} in line: {raw_line!r}"
                            )
                        try:
                            val = _float(tok[1:])
                        except ValueError as exc:
                            raise ValueError(
                                f"Malformed numeric value in token {tok!r} in line: {raw_line!r}"
                            ) from exc
                        if not (_neg_inf < val < _inf):
                            raise ValueError(
                                f"Non-finite numeric value in token {tok!r} in line: {raw_line!r}"
                            )
                        if axis in ("X", "x"):
                            x_val = val
                        elif axis in ("Y", "y"):
                            y_val = val
                        elif axis in ("E", "e"):
                            e_val = val
                        elif axis == "F":
                            last_f_tok = tok
                        elif axis in _arc_axes:
                            has_arc_param = True

                    if xyz_relative:
                        has_xy_disp = (x_val is not None and x_val != 0.0) or (
                            y_val is not None and y_val != 0.0
                        )
                        if x_val is not None:
                            cur_x = (cur_x if cur_x is not None else 0.0) + x_val
                        if y_val is not None:
                            cur_y = (cur_y if cur_y is not None else 0.0) + y_val
                    else:
                        has_xy_disp = False
                        if x_val is not None:
                            if cur_x is None or x_val != cur_x:
                                has_xy_disp = True
                            cur_x = x_val
                        if y_val is not None:
                            if not has_xy_disp and (cur_y is None or y_val != cur_y):
                                has_xy_disp = True
                            cur_y = y_val

                    if e_val is None:
                        continue
                    if is_relative_e:
                        delta_e = e_val
                        in_e += e_val
                    else:
                        delta_e = e_val - in_e
                        in_e = e_val

                is_arc = is_arc_cmd and has_arc_param
                if (
                    not is_g0
                    and can_accumulate
                    and current_layer is not None
                    and delta_e > 0.0
                    and (is_arc or has_xy_disp)
                ):
                    if is_solid_infill:
                        current_layer.solid_infill_e += delta_e
                    if is_total_solid:
                        current_layer.total_solid_e += delta_e
                    if is_sparse:
                        current_layer.sparse_infill_e += delta_e
                    if is_bridge:
                        current_layer.bridge_e += delta_e
                    if is_internal_bridge:
                        current_layer.internal_bridge_e += delta_e
                    if is_top_surface:
                        current_layer.top_surface_e += delta_e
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
            current_layer = _LayerAccumulator(
                index=layer_idx,
                uses_absolute_e=not is_relative_e,
            )
            machine.on_layer_change()
            is_solid_infill = False
            is_total_solid = False
            is_sparse = False
            is_bridge = False
            is_internal_bridge = False
            is_top_surface = False
            track_feature = False
            can_accumulate = False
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
                machine.apply_comment_directives(parsed)
                if parsed.feature_type is not None:
                    ctype = state.current_type
                    is_solid_infill = (
                        ctype in target_solid_set and ctype not in excluded_surface_set
                    )
                    is_total_solid = ctype in total_solid_set
                    is_sparse = ctype == _SPARSE_TYPE
                    is_bridge = ctype in _BRIDGE_TYPES
                    is_internal_bridge = ctype == _INTERNAL_BRIDGE_TYPE
                    is_top_surface = ctype == _TOP_SURFACE_TYPE
                    track_feature = (
                        is_solid_infill
                        or is_total_solid
                        or is_sparse
                        or is_bridge
                        or is_internal_bridge
                        or is_top_surface
                    )
                    can_accumulate = track_feature
                elif parsed.is_wipe_start:
                    can_accumulate = False
                elif parsed.is_wipe_end:
                    can_accumulate = track_feature
                elif parsed.is_boundary_reset:
                    is_solid_infill = False
                    is_total_solid = False
                    is_sparse = False
                    is_bridge = False
                    is_internal_bridge = False
                    is_top_surface = False
                    track_feature = False
                    can_accumulate = False
            continue

        cmd = parsed.command
        params = parsed.params

        if cmd in MOTION_COMMANDS:
            state.cur_x = cur_x
            state.cur_y = cur_y
            state.in_e = in_e
            step = machine.apply_motion(cmd, params)
            cur_x = state.cur_x
            cur_y = state.cur_y
            in_e = state.in_e

            if can_accumulate and current_layer is not None and step.is_extruding_xy:
                if is_solid_infill:
                    current_layer.solid_infill_e += step.delta_e
                if is_total_solid:
                    current_layer.total_solid_e += step.delta_e
                if is_sparse:
                    current_layer.sparse_infill_e += step.delta_e
                if is_bridge:
                    current_layer.bridge_e += step.delta_e
                if is_internal_bridge:
                    current_layer.internal_bridge_e += step.delta_e
                if is_top_surface:
                    current_layer.top_surface_e += step.delta_e
            continue

        state.cur_x = cur_x
        state.cur_y = cur_y
        state.in_e = in_e
        if machine.apply_modal_or_reset(cmd, params):
            cur_x = state.cur_x
            cur_y = state.cur_y
            in_e = state.in_e
            xyz_relative = state.xyz_relative
            is_relative_e = state.extrusion_mode is _relative_mode
            if current_layer is not None and not is_relative_e:
                current_layer.uses_absolute_e = True
            continue

        if cmd == "M200" and params.get("D", 0.0) > 0.0:
            if current_layer is None:
                deferred_m200_reason = _M200_SKIP_REASON
            else:
                return StreamAnalysis(
                    stats=[],
                    skip_reason=_M200_SKIP_REASON,
                    has_sentinel=has_sentinel,
                    line_ending=line_ending or "\n",
                )

    state.cur_x = cur_x
    state.cur_y = cur_y
    state.in_e = in_e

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
