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
_E_PARAM_RE: re.Pattern[str] = re.compile(
    rf"(?<=\s)E{_FLOAT_PATTERN}(?=\s|$|\*)",
    re.IGNORECASE,
)
_PARAM_RE_CACHE: dict[str, re.Pattern[str]] = {"E": _E_PARAM_RE}
_LAYER_CHANGE_RE = re.compile(r"^;\s*(?:LAYER_CHANGE|CHANGE_LAYER)\b")
_MOTION_COMMANDS: frozenset[str] = frozenset({"G0", "G1", "G2", "G3"})
_EXTRUDING_COMMANDS: frozenset[str] = frozenset({"G1", "G2", "G3"})
_ARC_COMMANDS: frozenset[str] = frozenset({"G2", "G3"})


def _norm_zero(val: float) -> float:
    return 0.0 if abs(val) < 1e-9 else val


def _is_layer_change_comment(stripped: str) -> bool:
    body = stripped[1:].lstrip()
    return body.startswith(("LAYER_CHANGE", "CHANGE_LAYER")) and bool(
        _LAYER_CHANGE_RE.match(stripped)
    )


def _flush_lazy_motion_state(
    state: RewriteState,
    last_x_line: str | None,
    last_y_line: str | None,
    last_e_line: str | None,
) -> None:
    if last_x_line is None and last_y_line is None and last_e_line is None:
        return

    parsed_cache: dict[str, ParsedLine] = {}

    def _get_parsed(line: str) -> ParsedLine:
        cached = parsed_cache.get(line)
        if cached is None:
            cached = parse_line(line)
            parsed_cache[line] = cached
        return cached

    if last_x_line is not None:
        x_val = _get_parsed(last_x_line).params.get("X")
        if x_val is not None:
            state.cur_x = x_val
    if last_y_line is not None:
        y_val = _get_parsed(last_y_line).params.get("Y")
        if y_val is not None:
            state.cur_y = y_val
    if last_e_line is not None and state.extrusion_mode is ExtrusionMode.ABSOLUTE:
        e_val = _get_parsed(last_e_line).params.get("E")
        if e_val is not None:
            e_offset = state.out_e - state.in_e
            state.in_e = e_val
            state.out_e = e_val + e_offset


def _emit_tail_passthrough(
    line_iter: Iterator[str],
    layer_idx: int,
    in_thumbnail: bool,
    layer_stats: Sequence[LayerStats],
    cfg: HullGuardConfig,
    line_ending: str,
) -> Iterator[str]:
    if not cfg.emit_debug_comments:
        yield from line_iter
        return

    for tail_line in line_iter:
        if in_thumbnail:
            if is_thumbnail_end_line(tail_line):
                in_thumbnail = False
            yield tail_line
            continue
        if tail_line and (tail_line[0] == ";" or tail_line[0].isspace()):
            if is_thumbnail_start_line(tail_line):
                in_thumbnail = True
                yield tail_line
                continue
            stripped_tail = tail_line if tail_line[0] == ";" else tail_line.lstrip()
            if (
                stripped_tail
                and stripped_tail[0] == ";"
                and _is_layer_change_comment(stripped_tail)
            ):
                layer_idx += 1
                yield tail_line
                solid_e = (
                    layer_stats[layer_idx].solid_infill_e if layer_idx < len(layer_stats) else 0.0
                )
                yield (
                    f"; HULLGUARD_DEBUG layer={layer_idx} flagged=0 "
                    f"solid_e={solid_e:.3f} mult=1.000{line_ending}"
                )
                continue
        yield tail_line


def _replace_param_token(code: str, letter: str, formatted_val: str) -> str:
    pattern = _PARAM_RE_CACHE.get(letter)
    if pattern is None:
        pattern = re.compile(
            rf"(?<=\s){re.escape(letter)}{_FLOAT_PATTERN}(?=\s|$|\*)",
            re.IGNORECASE,
        )
        _PARAM_RE_CACHE[letter] = pattern
    return pattern.sub(f"{letter}{formatted_val}", code, count=1)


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
    return parsed.command == "G91" and not state.explicit_e_mode


def rewrite_stream(
    lines: Iterable[str],
    layer_stats: Sequence[LayerStats],
    flagged_layers: set[int] | Mapping[int, float],
    cfg: HullGuardConfig,
    version: str,
    line_ending: str = "\n",
    counters: RewriteCounters | None = None,
) -> Iterator[str]:
    """Stream G-code lines in Pass 2, applying internal solid-infill flow attenuation."""
    state = RewriteState()
    layer_idx = -1
    in_thumbnail = False
    sentinel_emitted = False

    flagged_map: dict[int, float] = (
        dict(flagged_layers)
        if isinstance(flagged_layers, Mapping)
        else dict.fromkeys(flagged_layers, cfg.solid_flow_mult)
    )
    max_flagged_layer = max(flagged_map, default=-1)
    current_layer_mult: float | None = None
    last_x_line: str | None = None
    last_y_line: str | None = None
    last_e_line: str | None = None

    sentinel_line = f"; HULLGUARD_APPLIED v{version} cfg={cfg.config_hash()}{line_ending}"
    target_solid_set = {t.casefold() for t in cfg.target_solid_types}
    excluded_surface_set = {t.casefold() for t in cfg.excluded_surface_types}
    effective_target_solid = (
        target_solid_set | ({"internal bridge"} if cfg.attenuate_transition_bridges else set())
    ) - excluded_surface_set

    line_iter = iter(lines)
    is_first_line = True

    for raw_line in line_iter:
        if is_first_line:
            is_first_line = False
            if raw_line.startswith("\ufeff"):
                raw_line = raw_line[1:]

        if in_thumbnail:
            if is_thumbnail_end_line(raw_line):
                in_thumbnail = False
            yield raw_line
            continue
        if (
            raw_line
            and (raw_line[0] == ";" or raw_line[0].isspace())
            and is_thumbnail_start_line(raw_line)
        ):
            in_thumbnail = True
            yield raw_line
            continue

        if (
            layer_idx >= 0
            and current_layer_mult is None
            and not state.needs_m82_resync
            and not state.xyz_relative
            and (
                state.extrusion_mode is ExtrusionMode.RELATIVE
                or abs(state.out_e - state.in_e) <= 1e-6
            )
        ):
            if not raw_line:
                yield raw_line
                continue
            stripped = raw_line.lstrip() if raw_line[0].isspace() else raw_line
            if not stripped:
                yield raw_line
                continue
            c0 = stripped[0]
            if c0 == ";":
                if _is_layer_change_comment(stripped):
                    layer_idx += 1
                    state.current_type = ""
                    state.in_wipe = False
                    current_layer_mult = flagged_map.get(layer_idx)
                    if current_layer_mult is not None:
                        _flush_lazy_motion_state(state, last_x_line, last_y_line, last_e_line)
                        last_x_line = None
                        last_y_line = None
                        last_e_line = None
                    yield raw_line
                    if cfg.emit_debug_comments:
                        flagged_bit = 1 if current_layer_mult is not None else 0
                        solid_e = (
                            layer_stats[layer_idx].solid_infill_e
                            if layer_idx < len(layer_stats)
                            else 0.0
                        )
                        mult = current_layer_mult if current_layer_mult is not None else 1.0
                        yield (
                            f"; HULLGUARD_DEBUG layer={layer_idx} flagged={flagged_bit} "
                            f"solid_e={solid_e:.3f} mult={mult:.3f}{line_ending}"
                        )
                    if (
                        layer_idx > max_flagged_layer
                        and not state.needs_m82_resync
                        and abs(state.out_e - state.in_e) <= 1e-6
                    ):
                        yield from _emit_tail_passthrough(
                            line_iter, layer_idx, in_thumbnail, layer_stats, cfg, line_ending
                        )
                        return
                    continue
                yield raw_line
                continue

            if (
                c0 == "G"
                and len(stripped) >= 2
                and stripped[1] in ("0", "1", "2", "3")
                and (len(stripped) == 2 or stripped[2] in (" ", "\t", "\r", "\n", ";"))
            ):
                semi = stripped.find(";")
                code_part = stripped[:semi] if semi >= 0 else stripped
                if "X" in code_part or "x" in code_part:
                    last_x_line = raw_line
                if "Y" in code_part or "y" in code_part:
                    last_y_line = raw_line
                if state.extrusion_mode is ExtrusionMode.ABSOLUTE and (
                    " E" in code_part
                    or " e" in code_part
                    or "\tE" in code_part
                    or "\te" in code_part
                ):
                    last_e_line = raw_line
                yield raw_line
                continue

            needs_parse = (
                c0 in ("N", "n")
                or (c0 in ("M", "m") and len(stripped) >= 2 and stripped[1] in ("8", "0"))
                or (
                    c0 in ("G", "g")
                    and (c0 == "g" or (len(stripped) >= 2 and stripped[1] in ("9", "0")))
                )
            )
            if not needs_parse:
                yield raw_line
                continue

            _flush_lazy_motion_state(state, last_x_line, last_y_line, last_e_line)
            last_x_line = None
            last_y_line = None
            last_e_line = None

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
            current_layer_mult = flagged_map.get(layer_idx)
            yield raw_line
            if cfg.emit_debug_comments:
                flagged_bit = 1 if current_layer_mult is not None else 0
                solid_e = (
                    layer_stats[layer_idx].solid_infill_e if layer_idx < len(layer_stats) else 0.0
                )
                mult = current_layer_mult if current_layer_mult is not None else 1.0
                yield (
                    f"; HULLGUARD_DEBUG layer={layer_idx} flagged={flagged_bit} "
                    f"solid_e={solid_e:.3f} mult={mult:.3f}{line_ending}"
                )
            if (
                layer_idx > max_flagged_layer
                and not state.needs_m82_resync
                and abs(state.out_e - state.in_e) <= 1e-6
            ):
                yield from _emit_tail_passthrough(
                    line_iter, layer_idx, in_thumbnail, layer_stats, cfg, line_ending
                )
                return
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
            if (
                layer_idx > max_flagged_layer
                and not state.needs_m82_resync
                and abs(state.out_e - state.in_e) <= 1e-6
            ):
                yield from _emit_tail_passthrough(
                    line_iter, layer_idx, in_thumbnail, layer_stats, cfg, line_ending
                )
                return
            continue

        if cmd in _MOTION_COMMANDS:
            has_xy_disp = apply_motion_xy(state, params)
            has_e = "E" in params

            if layer_idx == -1:
                if has_e:
                    e_val = params["E"]
                    if state.extrusion_mode is ExtrusionMode.RELATIVE:
                        state.in_e += e_val
                        state.out_e += e_val
                    else:
                        state.in_e = e_val
                        state.out_e = e_val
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

            is_arc = cmd in _ARC_COMMANDS and ("I" in params or "J" in params or "R" in params)
            is_extruding_xy = (
                cmd in _EXTRUDING_COMMANDS and has_e and delta_e > 0.0 and (is_arc or has_xy_disp)
            )

            if has_e:
                scale = (
                    current_layer_mult
                    if (
                        not state.in_wipe
                        and current_layer_mult is not None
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
                    new_delta if state.extrusion_mode is ExtrusionMode.RELATIVE else state.out_e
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
                    new_code = _replace_param_token(new_code, "E", f"{_norm_zero(emitted_e):.5f}")
                    modified = True

            if modified:
                yield f"{new_code}{parsed.comment}{parsed.newline}"
            else:
                yield raw_line
            continue

        yield raw_line
