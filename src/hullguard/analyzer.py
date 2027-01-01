"""Pass-1 streaming G-code analyzer for HullGuard."""

from __future__ import annotations

import io
import math
import re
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
# Cap line length well below IEEE-754 float64 overflow (~309 integer digits) and bound regex work.
_MAX_SAFE_FLOAT_LEN = 200
# Intentionally narrower than hullguard.parser.FLOAT_PATTERN to match canonical slicer output.
_NUM_RE = r"-?\d++(?:\.\d++)?"
_CANONICAL_MOVE_RE: re.Pattern[str] = re.compile(
    rf"G([0123]) X({_NUM_RE}) Y({_NUM_RE})"
    rf"(?: (I{_NUM_RE} J{_NUM_RE}|R{_NUM_RE}))?"
    rf"(?: E({_NUM_RE}))?"
    rf"(?: F{_NUM_RE})?"
    r"(?:\r?\n)?\Z",
    re.ASCII,
)
_INF = math.inf
_NEG_INF = -math.inf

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


def _accumulate_layer_e(
    layer: _LayerAccumulator,
    delta_e: float,
    is_solid_infill: bool,
    is_total_solid: bool,
    is_sparse: bool,
    is_bridge: bool,
    is_internal_bridge: bool,
    is_top_surface: bool,
) -> None:
    """Accumulate extruded filament ``delta_e`` into active feature counters on ``layer``."""
    if is_solid_infill:
        layer.solid_infill_e += delta_e
    if is_total_solid:
        layer.total_solid_e += delta_e
    if is_sparse:
        layer.sparse_infill_e += delta_e
    if is_bridge:
        layer.bridge_e += delta_e
    if is_internal_bridge:
        layer.internal_bridge_e += delta_e
    if is_top_surface:
        layer.top_surface_e += delta_e


def _scan_pass1_motion_params(
    raw_line: str,
    code_slice: str,
    last_f_tok: str,
) -> tuple[float | None, float | None, float | None, bool, str]:
    """Scan a canonical Pass-1 ``G0``-``G3`` parameter slice without allocating token lists."""
    n = len(code_slice)
    if n > 0 and code_slice[n - 1] == "\n":
        n -= 1
        if n > 0 and code_slice[n - 1] == "\r":
            n -= 1
    while n > 0 and code_slice[n - 1] in (" ", "\t"):
        n -= 1

    has_tab = "\t" in code_slice[:n]
    x_val: float | None = None
    y_val: float | None = None
    e_val: float | None = None
    has_arc_param = False

    idx = 0
    while idx < n:
        if not has_tab:
            if code_slice[idx] == " ":
                idx += 1
                continue
            tok_start = idx
            next_space = code_slice.find(" ", idx, n)
            if next_space < 0:
                tok_end = n
                idx = n
            else:
                tok_end = next_space
                idx = next_space + 1
        else:
            if code_slice[idx].isspace():
                idx += 1
                continue
            tok_start = idx
            tok_end = idx
            while tok_end < n and not code_slice[tok_end].isspace():
                tok_end += 1
            idx = tok_end

        tok = code_slice[tok_start:tok_end]
        if tok == last_f_tok:
            continue
        if len(tok) < 2:
            raise ValueError(f"Malformed G-code parameter token {tok!r} in line: {raw_line!r}")
        axis = tok[0]
        if axis not in _FAST_AXES and not axis.isalpha():
            raise ValueError(f"Malformed G-code parameter token {tok!r} in line: {raw_line!r}")
        try:
            val = float(tok[1:])
        except ValueError as exc:
            raise ValueError(
                f"Malformed numeric value in token {tok!r} in line: {raw_line!r}"
            ) from exc
        if not (_NEG_INF < val < _INF):
            raise ValueError(f"Non-finite numeric value in token {tok!r} in line: {raw_line!r}")
        if axis in ("X", "x"):
            x_val = val
        elif axis in ("Y", "y"):
            y_val = val
        elif axis in ("E", "e"):
            e_val = val
        elif axis == "F":
            last_f_tok = tok
        elif axis in _ARC_AXES:
            has_arc_param = True

    return (x_val, y_val, e_val, has_arc_param, last_f_tok)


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

    _fast_motion_prefixes = _FAST_MOTION_PREFIXES
    _relative_mode = ExtrusionMode.RELATIVE
    _line_match = _CANONICAL_MOVE_RE.match
    _float = float
    _max_safe_float_len = _MAX_SAFE_FLOAT_LEN
    _accumulate = _accumulate_layer_e
    last_f_tok = ""

    cur_x = state.cur_x
    cur_y = state.cur_y
    in_e = state.in_e
    xyz_relative = state.xyz_relative
    is_relative_e = state.extrusion_mode is _relative_mode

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

        if len(raw_line) < _max_safe_float_len:
            m = _line_match(raw_line)
            if m is not None:
                cmd_digit, x_str, y_str, arc_str, e_str = m.groups()
                rx = _float(x_str)
                ry = _float(y_str)
                if xyz_relative:
                    has_xy_disp = rx != 0.0 or ry != 0.0
                    cur_x = (cur_x if cur_x is not None else 0.0) + rx
                    cur_y = (cur_y if cur_y is not None else 0.0) + ry
                else:
                    has_xy_disp = cur_x is None or rx != cur_x or cur_y is None or ry != cur_y
                    cur_x = rx
                    cur_y = ry

                if e_str is None:
                    continue
                re_val = _float(e_str)
                if is_relative_e:
                    delta_e = re_val
                    in_e += re_val
                else:
                    delta_e = re_val - in_e
                    in_e = re_val

                if (
                    cmd_digit != "0"
                    and can_accumulate
                    and current_layer is not None
                    and delta_e > 0.0
                    and (has_xy_disp or (arc_str is not None and cmd_digit in ("2", "3")))
                ):
                    _accumulate(
                        current_layer,
                        delta_e,
                        is_solid_infill,
                        is_total_solid,
                        is_sparse,
                        is_bridge,
                        is_internal_bridge,
                        is_top_surface,
                    )
                continue

        if raw_line.startswith(_fast_motion_prefixes):
            semi_idx = raw_line.find(";")
            code_slice = raw_line[3:semi_idx] if semi_idx >= 0 else raw_line[3:]
            if "*" not in code_slice:
                cmd_digit = raw_line[1]
                is_g0 = cmd_digit == "0"
                is_arc_cmd = cmd_digit in ("2", "3")
                x_val, y_val, e_val, has_arc_param, last_f_tok = _scan_pass1_motion_params(
                    raw_line, code_slice, last_f_tok
                )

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
                    _accumulate(
                        current_layer,
                        delta_e,
                        is_solid_infill,
                        is_total_solid,
                        is_sparse,
                        is_bridge,
                        is_internal_bridge,
                        is_top_surface,
                    )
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
                _accumulate(
                    current_layer,
                    step.delta_e,
                    is_solid_infill,
                    is_total_solid,
                    is_sparse,
                    is_bridge,
                    is_internal_bridge,
                    is_top_surface,
                )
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
