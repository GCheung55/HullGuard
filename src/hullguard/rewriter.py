"""Pass-2 streaming G-code rewriter for HullGuard."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence

from hullguard.config import HullGuardConfig
from hullguard.models import (
    ExtrusionMode,
    LayerStats,
    RewriteCounters,
    RewriteState,
)
from hullguard.parser import (
    ParsedLine,
    apply_motion_xy,
    is_thumbnail_end_line,
    is_thumbnail_start_line,
    parse_line,
)

_FLOAT_PATTERN = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_MOTION_COMMANDS: frozenset[str] = frozenset({"G0", "G1", "G2", "G3"})
_EXTRUDING_COMMANDS: frozenset[str] = frozenset({"G1", "G2", "G3"})
_ARC_COMMANDS: frozenset[str] = frozenset({"G2", "G3"})


def _norm_zero(val: float) -> float:
    return 0.0 if abs(val) < 1e-9 else val


def _replace_param_token(code: str, letter: str, formatted_val: str) -> str:
    pattern = rf"(?<=\s){re.escape(letter)}{_FLOAT_PATTERN}(?=\s|$|\*)"
    return re.sub(
        pattern,
        f"{letter}{formatted_val}",
        code,
        count=1,
        flags=re.IGNORECASE,
    )


def _append_param_token(code: str, letter: str, formatted_val: str) -> str:
    stripped = code.rstrip()
    trailing_ws = code[len(stripped) :]
    return f"{stripped} {letter}{formatted_val}{trailing_ws}"


def _should_flush_local_g92(
    parsed: ParsedLine,
    state: RewriteState,
    cfg: HullGuardConfig,
    effective_target_solid: set[str],
) -> bool:
    if (
        cfg.m82_resync_mode != "local_g92"
        or state.extrusion_mode is not ExtrusionMode.ABSOLUTE
        or not state.needs_m82_resync
    ):
        return False

    if parsed.is_layer_change or parsed.is_boundary_reset:
        return True
    if (
        parsed.feature_type is not None
        and parsed.feature_type.casefold() not in effective_target_solid
    ):
        return True
    if parsed.command == "M83":
        return True
    if parsed.command == "G91" and not state.explicit_e_mode:
        return True
    return False


def rewrite_stream(
    lines: Iterable[str],
    layer_stats: Sequence[LayerStats],
    flagged_layers: set[int] | Mapping[int, float],
    speed_caps: Sequence[float | None],
    cfg: HullGuardConfig,
    version: str,
    line_ending: str = "\n",
    counters: RewriteCounters | None = None,
) -> Iterator[str]:
    """Stream G-code lines in Pass 2, applying flow attenuation and optional speed caps."""
    state = RewriteState()
    layer_idx = -1
    in_thumbnail = False
    sentinel_emitted = False

    sentinel_line = f"; HULLGUARD_APPLIED v{version} cfg={cfg.config_hash()}{line_ending}"
    target_solid_set = {t.casefold() for t in cfg.target_solid_types}
    excluded_surface_set = {t.casefold() for t in cfg.excluded_surface_types}
    effective_target_solid = (
        target_solid_set
        | ({"internal bridge"} if cfg.attenuate_transition_bridges else set())
    ) - excluded_surface_set
    outer_wall_set = {t.casefold() for t in cfg.outer_wall_types}

    for line_num, raw_line in enumerate(lines):
        if line_num == 0 and raw_line.startswith("\ufeff"):
            raw_line = raw_line[1:]

        if in_thumbnail:
            if is_thumbnail_end_line(raw_line):
                in_thumbnail = False
            yield raw_line
            continue
        if is_thumbnail_start_line(raw_line):
            in_thumbnail = True
            yield raw_line
            continue

        parsed = parse_line(raw_line)

        if _should_flush_local_g92(parsed, state, cfg, effective_target_solid):
            yield f"G92 E{_norm_zero(state.in_e):.5f}{line_ending}"
            state.out_e = state.in_e
            state.needs_m82_resync = False
            if counters is not None:
                counters.g92_resyncs_emitted += 1

        if parsed.is_layer_change:
            if not sentinel_emitted:
                yield sentinel_line
                sentinel_emitted = True
            layer_idx += 1
            state.current_type = ""
            state.in_wipe = False
            yield raw_line
            if cfg.emit_debug_comments:
                flagged_bit = 1 if layer_idx in flagged_layers else 0
                solid_e = (
                    layer_stats[layer_idx].solid_infill_e
                    if layer_idx < len(layer_stats)
                    else 0.0
                )
                cap = speed_caps[layer_idx] if layer_idx < len(speed_caps) else None
                cap_str = f"{cap:.1f}" if cap is not None else "none"
                yield (
                    f"; HULLGUARD_DEBUG layer={layer_idx} flagged={flagged_bit} "
                    f"solid_e={solid_e:.3f} cap_f={cap_str}{line_ending}"
                )
            continue

        cmd = parsed.command
        if cmd is None:
            if layer_idx >= 0:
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
            yield raw_line
            if layer_idx == -1 and parsed.is_header_block_end and not sentinel_emitted:
                yield sentinel_line
                sentinel_emitted = True
            continue

        params = parsed.params

        if cmd == "M82":
            state.extrusion_mode = ExtrusionMode.ABSOLUTE
            state.explicit_e_mode = True
            yield raw_line
            continue
        if cmd == "M83":
            state.extrusion_mode = ExtrusionMode.RELATIVE
            state.explicit_e_mode = True
            yield raw_line
            continue
        if cmd == "G90":
            state.xyz_relative = False
            if not state.explicit_e_mode:
                state.extrusion_mode = ExtrusionMode.ABSOLUTE
            yield raw_line
            continue
        if cmd == "G91":
            state.xyz_relative = True
            if not state.explicit_e_mode:
                state.extrusion_mode = ExtrusionMode.RELATIVE
            yield raw_line
            continue
        if cmd == "G92":
            if "E" in params:
                e_reset = params["E"]
                state.in_e = e_reset
                state.out_e = e_reset
                state.needs_m82_resync = False
            if "X" in params:
                state.cur_x = params["X"]
            if "Y" in params:
                state.cur_y = params["Y"]
            yield raw_line
            continue

        if cmd in _MOTION_COMMANDS:
            has_xy_disp = apply_motion_xy(state, params)
            has_e = "E" in params
            line_f = params.get("F")

            if layer_idx == -1:
                if has_e:
                    e_val = params["E"]
                    if state.extrusion_mode is ExtrusionMode.RELATIVE:
                        state.in_e += e_val
                        state.out_e += e_val
                    else:
                        state.in_e = e_val
                        state.out_e = e_val
                if line_f is not None:
                    state.intended_modal_f = line_f
                    state.emitted_modal_f = line_f
                yield raw_line
                continue

            new_code = parsed.code
            modified = False

            delta_e = 0.0
            e_val = 0.0
            if has_e:
                e_val = params["E"]
                if state.extrusion_mode is ExtrusionMode.RELATIVE:
                    delta_e = e_val
                    state.in_e += e_val
                else:
                    delta_e = e_val - state.in_e
                    state.in_e = e_val

            is_arc = cmd in _ARC_COMMANDS and (
                "I" in params or "J" in params or "R" in params
            )
            is_extruding_xy = (
                cmd in _EXTRUDING_COMMANDS
                and has_e
                and delta_e > 0.0
                and (is_arc or has_xy_disp)
            )

            if has_e:
                if isinstance(flagged_layers, Mapping):
                    layer_mult = flagged_layers.get(layer_idx)
                else:
                    layer_mult = cfg.solid_flow_mult if layer_idx in flagged_layers else None

                scale = (
                    layer_mult
                    if (
                        cfg.enable_flow_attenuation
                        and not state.in_wipe
                        and layer_mult is not None
                        and state.current_type in effective_target_solid
                        and is_extruding_xy
                    )
                    else 1.0
                )
                if scale != 1.0 and counters is not None:
                    counters.moves_flow_scaled += 1

                new_delta = delta_e * scale
                state.out_e += new_delta
                emitted_e = (
                    new_delta
                    if state.extrusion_mode is ExtrusionMode.RELATIVE
                    else state.out_e
                )

                if (
                    state.extrusion_mode is ExtrusionMode.ABSOLUTE
                    and cfg.m82_resync_mode == "local_g92"
                    and abs(state.out_e - state.in_e) > 1e-6
                ):
                    state.needs_m82_resync = True

                if scale != 1.0 or (
                    state.extrusion_mode is ExtrusionMode.ABSOLUTE
                    and abs(state.out_e - e_val) > 1e-6
                ):
                    new_code = _replace_param_token(
                        new_code, "E", f"{_norm_zero(emitted_e):.5f}"
                    )
                    modified = True

            if cfg.enable_speed_smoothing:
                if line_f is not None:
                    state.intended_modal_f = line_f

                cap_f = speed_caps[layer_idx] if layer_idx < len(speed_caps) else None
                if (
                    not state.in_wipe
                    and state.current_type in outer_wall_set
                    and is_extruding_xy
                    and cap_f is not None
                    and state.intended_modal_f is not None
                    and state.intended_modal_f > cap_f + 1.0
                ):
                    target = cap_f
                    if counters is not None:
                        counters.moves_speed_capped += 1
                else:
                    target = state.intended_modal_f

                if target is not None:
                    if line_f is not None:
                        if abs(line_f - target) > 0.5:
                            new_code = _replace_param_token(
                                new_code, "F", f"{target:.1f}"
                            )
                            modified = True
                            state.emitted_modal_f = target
                        else:
                            state.emitted_modal_f = line_f
                    else:
                        if (
                            state.emitted_modal_f is None
                            or abs(target - state.emitted_modal_f) > 0.5
                        ):
                            new_code = _append_param_token(
                                new_code, "F", f"{target:.1f}"
                            )
                            modified = True
                            state.emitted_modal_f = target

            if modified:
                yield f"{new_code}{parsed.comment}{parsed.newline}"
            else:
                yield raw_line
            continue

        yield raw_line
