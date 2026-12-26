"""Pass-2 streaming G-code rewriter for HullGuard."""

from __future__ import annotations

import itertools
import math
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
    is_layer_change_line,
    is_thumbnail_end_line,
    is_thumbnail_start_line,
    parse_line,
)
from hullguard.state import MOTION_COMMANDS, GCodeStateMachine

_E_PARAM_RE: re.Pattern[str] = re.compile(
    r"(?<=\s)E([^\s*]+)",
    re.IGNORECASE,
)
_PARAM_RE_CACHE: dict[str, re.Pattern[str]] = {"E": _E_PARAM_RE}
_INF = math.inf


def _norm_zero(val: float) -> float:
    return 0.0 if abs(val) < 1e-9 else val


def _flush_lazy_motion_state(
    state: RewriteState,
    last_x_line: str | None,
    last_y_line: str | None,
    last_e_line: str | None,
    rel_e_accum: float = 0.0,
) -> None:
    if last_x_line is None and last_y_line is None and last_e_line is None and rel_e_accum == 0.0:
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
    if rel_e_accum != 0.0 and state.extrusion_mode is ExtrusionMode.RELATIVE:
        state.in_e += rel_e_accum
        state.out_e += rel_e_accum


def _can_enter_tail_passthrough(
    layer_idx: int,
    max_flagged_layer: int,
    last_absolute_e_layer: int,
    num_layers: int,
    state: RewriteState,
) -> bool:
    if layer_idx <= max_flagged_layer or state.needs_m82_resync:
        return False
    if abs(state.out_e - state.in_e) <= 1e-6:
        return True
    return (
        state.extrusion_mode is ExtrusionMode.RELATIVE
        and layer_idx < num_layers
        and layer_idx > last_absolute_e_layer
    )


def _format_debug_comment(
    layer_idx: int,
    layer_stats: Sequence[LayerStats],
    current_layer_mult: float | None,
    line_ending: str,
) -> str:
    flagged_bit = 1 if current_layer_mult is not None else 0
    solid_e = layer_stats[layer_idx].solid_infill_e if layer_idx < len(layer_stats) else 0.0
    mult = current_layer_mult if current_layer_mult is not None else 1.0
    return (
        f"; HULLGUARD_DEBUG layer={layer_idx} flagged={flagged_bit} "
        f"solid_e={solid_e:.3f} mult={mult:.3f}{line_ending}"
    )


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
            if is_layer_change_line(tail_line):
                layer_idx += 1
                yield tail_line
                yield _format_debug_comment(layer_idx, layer_stats, None, line_ending)
                continue
        yield tail_line


def _replace_param_token(code: str, letter: str, formatted_val: str) -> str:
    pattern = _PARAM_RE_CACHE.get(letter)
    if pattern is None:
        pattern = re.compile(
            rf"(?<=\s){re.escape(letter)}([^\s*]+)",
            re.IGNORECASE,
        )
        _PARAM_RE_CACHE[letter] = pattern
    finite_matches: list[re.Match[str]] = []
    for match in pattern.finditer(code):
        try:
            val = float(match.group(1))
        except ValueError:
            continue
        if math.isfinite(val):
            finite_matches.append(match)
    if not finite_matches:
        return code
    if len(finite_matches) == 1:
        match = finite_matches[0]
        return f"{code[: match.start()]}{letter}{formatted_val}{code[match.end() :]}"
    parts: list[str] = []
    cursor = 0
    for dup in finite_matches[:-1]:
        parts.append(code[cursor : dup.start() - 1])
        cursor = dup.end()
    last = finite_matches[-1]
    parts.append(code[cursor : last.start()])
    parts.append(f"{letter}{formatted_val}")
    parts.append(code[last.end() :])
    return "".join(parts)


def _validate_fast_motion_params(
    code_part: str,
    *,
    need_e: bool = False,
) -> tuple[bool, float | None]:
    """Validate parameter tokens on a fast-path G0-G3 line.

    Returns ``(is_valid, e_val)``. When ``need_e`` is ``True``, ``e_val`` holds the
    single finite ``E`` parameter value if present, or ``None`` if no ``E`` token
    appears; duplicate ``E`` tokens return ``(False, None)`` so the caller falls back
    to ``parse_line()``.
    """
    e_val: float | None = None
    if "\t" not in code_part and "*" not in code_part:
        n = len(code_part)
        if n > 0 and code_part[n - 1] == "\n":
            n -= 1
            if n > 0 and code_part[n - 1] == "\r":
                n -= 1
        while n > 0 and code_part[n - 1] == " ":
            n -= 1

        idx = 0
        while idx < n and code_part[idx] == " ":
            idx += 1
        idx += 2  # Skip canonical 2-char opcode (G0/G1/G2/G3)

        while idx < n:
            if code_part[idx] == " ":
                idx += 1
                continue
            tok_start = idx
            next_space = code_part.find(" ", idx, n)
            if next_space < 0:
                tok_end = n
                idx = n
            else:
                tok_end = next_space
                idx = next_space + 1

            if tok_end - tok_start < 2:
                return (False, None)
            letter = code_part[tok_start]
            if not letter.isalpha():
                return (False, None)
            try:
                val = float(code_part[tok_start + 1 : tok_end])
            except ValueError:
                return (False, None)
            if not (-_INF < val < _INF):
                return (False, None)
            if need_e and (letter == "E" or letter == "e"):
                if e_val is not None:
                    return (False, None)
                e_val = val
        return (True, e_val)

    s = code_part.rstrip(" \t\r\n")
    if "*" in s:
        star_pos = s.rfind("*")
        checksum_part = s[star_pos + 1 :]
        if not (checksum_part and checksum_part.isascii() and checksum_part.isdigit()):
            return (False, None)
        s = s[:star_pos].rstrip(" \t")
        if "*" in s:
            return (False, None)

    tokens = s.split()
    for tok in tokens[1:]:
        if len(tok) < 2 or not tok[0].isalpha():
            return (False, None)
        try:
            val = float(tok[1:])
        except ValueError:
            return (False, None)
        if not (-_INF < val < _INF):
            return (False, None)
        if need_e and (tok[0] == "E" or tok[0] == "e"):
            if e_val is not None:
                return (False, None)
            e_val = val
    return (True, e_val)


def _shift_e_token_fast(
    raw_line: str,
    code_part: str,
    e_offset: float,
    space_e_pos: int | None = None,
) -> str | None:
    """Shift a single canonical E token in ``code_part`` (prefix of ``raw_line``) by ``e_offset``.

    Returns the rewritten line when all parameters are valid and a single finite E parameter
    token is found and shifted, or ``None`` when the line has missing, duplicate, malformed,
    or non-finite parameters and should fall back to ``parse_line``.
    """
    has_tab = "\t" in code_part
    if not has_tab and "*" not in code_part:
        n = len(code_part)
        if n > 0 and code_part[n - 1] == "\n":
            n -= 1
            if n > 0 and code_part[n - 1] == "\r":
                n -= 1
        while n > 0 and code_part[n - 1] == " ":
            n -= 1

        idx = 0
        while idx < n and code_part[idx] == " ":
            idx += 1
        idx += 2  # Skip canonical 2-char opcode (G0/G1/G2/G3)

        e_val: float | None = None
        e_start = -1
        e_end = -1
        while idx < n:
            if code_part[idx] == " ":
                idx += 1
                continue
            tok_start = idx
            next_space = code_part.find(" ", idx, n)
            if next_space < 0:
                tok_end = n
                idx = n
            else:
                tok_end = next_space
                idx = next_space + 1

            if tok_end - tok_start < 2:
                return None
            letter = code_part[tok_start]
            if not letter.isalpha():
                return None
            try:
                val = float(code_part[tok_start + 1 : tok_end])
            except ValueError:
                return None
            if not (-_INF < val < _INF):
                return None
            if letter == "E" or letter == "e":
                if e_val is not None:
                    return None
                e_val = val
                e_start = tok_start
                e_end = tok_end

        if e_val is None:
            return None
        shifted = e_val + e_offset
        if -1e-9 < shifted < 1e-9:
            shifted = 0.0
        return f"{raw_line[:e_start]}E{shifted:.5f}{raw_line[e_end:]}"

    valid, _ = _validate_fast_motion_params(code_part)
    if not valid:
        return None

    pos = code_part.find(" E") if space_e_pos is None else space_e_pos
    if pos >= 0:
        if (
            code_part.find(" E", pos + 2) >= 0
            or " e" in code_part
            or (has_tab and ("\tE" in code_part or "\te" in code_part))
        ):
            return None
        e_start = pos + 1
    else:
        e_start = -1
        for sep in (" e", "\tE", "\te"):
            p = code_part.find(sep)
            if p >= 0:
                if e_start >= 0 or code_part.find(sep, p + 2) >= 0:
                    return None
                e_start = p + 1
        if e_start < 0:
            return None

    val_start = e_start + 1
    end = code_part.find(" ", val_start)
    if end < 0:
        end = len(code_part)
        if end > val_start and raw_line[end - 1] == "\n":
            end -= 1
            if end > val_start and raw_line[end - 1] == "\r":
                end -= 1

    tok = raw_line[val_start:end]
    if has_tab and "\t" in tok:
        end = val_start + tok.find("\t")
        tok = raw_line[val_start:end]

    try:
        e_val = float(tok)
    except ValueError:
        star_pos = tok.find("*")
        if star_pos < 0:
            return None
        end = val_start + star_pos
        checksum_part = code_part[end + 1 :].rstrip(" \t\r\n")
        if not (checksum_part and checksum_part.isascii() and checksum_part.isdigit()):
            return None
        try:
            e_val = float(raw_line[val_start:end])
        except ValueError:
            return None

    if not (-_INF < e_val < _INF):
        return None

    shifted = e_val + e_offset
    if -1e-9 < shifted < 1e-9:
        shifted = 0.0
    return f"{raw_line[:e_start]}E{shifted:.5f}{raw_line[end:]}"


def _rewrite_target_move_fast(
    raw_line: str,
    start_idx: int,
    state: RewriteState,
    layer_mult: float,
    local_g92_mode: bool,
    counters: RewriteCounters | None,
    is_arc_cmd: bool = False,
) -> str | None:
    """Fast-path rewrite for a canonical ``G1``/``G2``/``G3`` move inside a target feature.

    Scans the code segment once without regex or token-list allocation, validates all numeric
    parameters, updates ``state`` and ``counters`` with exact ``apply_motion`` semantics, and
    splices the formatted ``E`` value directly into ``raw_line``. Returns ``None`` to fall back
    to ``parse_line`` on checksums, tabs, duplicate ``X``/``Y``/``E`` tokens, or malformed or
    non-finite parameters (leaving ``state`` unmodified).
    """
    semi_idx = raw_line.find(";")
    code_end = semi_idx if semi_idx >= 0 else len(raw_line)
    if semi_idx < 0 and code_end > 0 and raw_line[code_end - 1] == "\n":
        code_end -= 1
        if code_end > 0 and raw_line[code_end - 1] == "\r":
            code_end -= 1

    code_part = raw_line[:code_end]
    if "*" in code_part or "\t" in code_part:
        return None

    x_val: float | None = None
    y_val: float | None = None
    e_val: float | None = None
    e_start = -1
    e_end = -1
    has_arc_param = False

    idx = start_idx + 1
    while idx < code_end:
        if raw_line[idx] == " ":
            idx += 1
            continue
        tok_start = idx
        next_space = raw_line.find(" ", idx, code_end)
        if next_space < 0:
            tok_end = code_end
            idx = code_end
        else:
            tok_end = next_space
            idx = next_space + 1

        if tok_end - tok_start < 2:
            return None
        letter = raw_line[tok_start]
        try:
            val = float(raw_line[tok_start + 1 : tok_end])
        except ValueError:
            return None
        if not (-_INF < val < _INF):
            return None

        if letter == "X" or letter == "x":
            if x_val is not None:
                return None
            x_val = val
        elif letter == "Y" or letter == "y":
            if y_val is not None:
                return None
            y_val = val
        elif letter == "E" or letter == "e":
            if e_val is not None:
                return None
            e_val = val
            e_start = tok_start
            e_end = tok_end
        elif letter in ("I", "i", "J", "j", "R", "r"):
            has_arc_param = True
        elif not letter.isalpha():
            return None

    has_xy_disp = (x_val is not None and (state.cur_x is None or x_val != state.cur_x)) or (
        y_val is not None and (state.cur_y is None or y_val != state.cur_y)
    )
    if x_val is not None:
        state.cur_x = x_val
    if y_val is not None:
        state.cur_y = y_val

    if e_val is None:
        return raw_line

    is_arc = is_arc_cmd and has_arc_param
    if state.extrusion_mode is ExtrusionMode.RELATIVE:
        state.in_e += e_val
        if e_val > 0.0 and (is_arc or has_xy_disp) and layer_mult != 1.0:
            if counters is not None:
                counters.moves_flow_scaled += 1
            new_delta = e_val * layer_mult
            state.out_e += new_delta
            emitted_e = 0.0 if -1e-9 < new_delta < 1e-9 else new_delta
            return f"{raw_line[:e_start]}E{emitted_e:.5f}{raw_line[e_end:]}"
        state.out_e += e_val
        return raw_line

    delta_e = e_val - state.in_e
    state.in_e = e_val
    if delta_e > 0.0 and (is_arc or has_xy_disp) and layer_mult != 1.0:
        if counters is not None:
            counters.moves_flow_scaled += 1
        new_delta = delta_e * layer_mult
        scaled = True
    else:
        new_delta = delta_e
        scaled = False

    out_e = state.out_e + new_delta
    state.out_e = out_e
    drift = out_e - e_val
    has_drift = drift > 1e-6 or drift < -1e-6
    if local_g92_mode and has_drift:
        state.needs_m82_resync = True
    if scaled or has_drift:
        emitted_e = 0.0 if -1e-9 < out_e < 1e-9 else out_e
        return f"{raw_line[:e_start]}E{emitted_e:.5f}{raw_line[e_end:]}"
    return raw_line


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
    machine = GCodeStateMachine(track_output_e=True)
    state = machine.state
    layer_idx = -1
    in_thumbnail = False
    sentinel_emitted = False

    flagged_map: dict[int, float] = (
        dict(flagged_layers)
        if isinstance(flagged_layers, Mapping)
        else dict.fromkeys(flagged_layers, cfg.solid_flow_mult)
    )
    max_flagged_layer = max(flagged_map, default=-1)
    num_layers = len(layer_stats)
    last_absolute_e_layer = max(
        (s.index for s in layer_stats if s.uses_absolute_e),
        default=-1,
    )
    current_layer_mult: float | None = None
    target_mult: float | None = None
    local_g92_mode = cfg.m82_resync_mode == "local_g92"
    last_x_line: str | None = None
    last_y_line: str | None = None
    last_e_line: str | None = None
    rel_e_accum = 0.0
    last_yielded = ""

    sentinel_line = f"; HULLGUARD_APPLIED v{version} cfg={cfg.config_hash()}{line_ending}"
    target_solid_set = {t.casefold() for t in cfg.target_solid_types}
    excluded_surface_set = {t.casefold() for t in cfg.excluded_surface_types}
    effective_target_solid = (
        target_solid_set | ({"internal bridge"} if cfg.attenuate_transition_bridges else set())
    ) - excluded_surface_set

    line_iter = iter(lines)
    is_first_line = True
    abs_mode = ExtrusionMode.ABSOLUTE

    for raw_line in line_iter:
        if is_first_line:
            is_first_line = False
            if raw_line.startswith("\ufeff"):
                raw_line = raw_line[1:]

        if in_thumbnail:
            if is_thumbnail_end_line(raw_line):
                in_thumbnail = False
            if raw_line:
                last_yielded = raw_line
            yield raw_line
            continue
        if raw_line:
            first_ch = raw_line[0]
            if (
                first_ch != "G"
                and (first_ch == ";" or first_ch.isspace())
                and is_thumbnail_start_line(raw_line)
            ):
                in_thumbnail = True
                last_yielded = raw_line
                yield raw_line
                continue
        else:
            first_ch = ""

        if (
            layer_idx >= 0
            and current_layer_mult is None
            and not state.needs_m82_resync
            and not state.xyz_relative
        ):
            is_abs_e = state.extrusion_mode is abs_mode
            e_offset = state.out_e - state.in_e if is_abs_e else 0.0
            has_offset = is_abs_e and (e_offset > 1e-6 or e_offset < -1e-6)
            needs_rel_e_track = (not is_abs_e) and not (
                layer_idx < num_layers and layer_idx > last_absolute_e_layer
            )
            fallback_line: str | None = None

            for cur_line in itertools.chain((raw_line,), line_iter):
                if cur_line.startswith(("G1 ", "G0 ", "G2 ", "G3 ")):
                    code_part = cur_line[: cur_line.find(";")] if ";" in cur_line else cur_line
                    if has_offset:
                        space_e_pos = code_part.find(" E")
                        has_e = (
                            space_e_pos >= 0
                            or " e" in code_part
                            or "\tE" in code_part
                            or "\te" in code_part
                        )
                        if has_e:
                            out_line = _shift_e_token_fast(
                                cur_line, code_part, e_offset, space_e_pos
                            )
                            if out_line is None:
                                fallback_line = cur_line
                                break
                            last_e_line = cur_line
                            if local_g92_mode:
                                state.needs_m82_resync = True
                        else:
                            valid, _ = _validate_fast_motion_params(code_part)
                            if not valid:
                                fallback_line = cur_line
                                break
                            out_line = cur_line
                        if "X" in code_part or "x" in code_part:
                            last_x_line = cur_line
                        if "Y" in code_part or "y" in code_part:
                            last_y_line = cur_line
                        last_yielded = out_line
                        yield out_line
                        continue
                    if needs_rel_e_track:
                        valid, rel_e_val = _validate_fast_motion_params(code_part, need_e=True)
                        if not valid:
                            fallback_line = cur_line
                            break
                        if rel_e_val is not None:
                            rel_e_accum += rel_e_val
                    else:
                        valid, _ = _validate_fast_motion_params(code_part)
                        if not valid:
                            fallback_line = cur_line
                            break
                    if "X" in code_part or "x" in code_part:
                        last_x_line = cur_line
                    if "Y" in code_part or "y" in code_part:
                        last_y_line = cur_line
                    if is_abs_e and (
                        " E" in code_part
                        or " e" in code_part
                        or "\tE" in code_part
                        or "\te" in code_part
                    ):
                        last_e_line = cur_line
                    last_yielded = cur_line
                    yield cur_line
                    continue

                if not cur_line:
                    yield cur_line
                    continue

                first = cur_line[0]
                stripped = cur_line.lstrip() if first.isspace() else cur_line
                if not stripped:
                    last_yielded = cur_line
                    yield cur_line
                    continue

                c0 = stripped[0]
                if c0 == ";":
                    if is_thumbnail_start_line(stripped):
                        in_thumbnail = True
                        last_yielded = cur_line
                        yield cur_line
                        break
                    if state.needs_m82_resync and stripped[1:].lstrip().startswith(
                        (
                            "LAYER_CHANGE",
                            "CHANGE_LAYER",
                            "TYPE",
                            "FEATURE",
                            "CP TOOLCHANGE START",
                            "EXECUTABLE_BLOCK_END",
                        )
                    ):
                        fallback_line = cur_line
                        break
                    if is_layer_change_line(stripped):
                        layer_idx += 1
                        machine.on_layer_change()
                        current_layer_mult = flagged_map.get(layer_idx)
                        target_mult = None
                        if current_layer_mult is not None:
                            _flush_lazy_motion_state(
                                state, last_x_line, last_y_line, last_e_line, rel_e_accum
                            )
                            last_x_line = None
                            last_y_line = None
                            last_e_line = None
                            rel_e_accum = 0.0
                        else:
                            needs_rel_e_track = (not is_abs_e) and not (
                                layer_idx < num_layers and layer_idx > last_absolute_e_layer
                            )
                            if not needs_rel_e_track and rel_e_accum != 0.0:
                                state.in_e += rel_e_accum
                                state.out_e += rel_e_accum
                                rel_e_accum = 0.0
                        last_yielded = cur_line
                        yield cur_line
                        if cfg.emit_debug_comments:
                            dbg_line = _format_debug_comment(
                                layer_idx, layer_stats, current_layer_mult, line_ending
                            )
                            last_yielded = dbg_line
                            yield dbg_line
                        if current_layer_mult is not None:
                            break
                        if _can_enter_tail_passthrough(
                            layer_idx,
                            max_flagged_layer,
                            last_absolute_e_layer,
                            num_layers,
                            state,
                        ):
                            yield from _emit_tail_passthrough(
                                line_iter, layer_idx, in_thumbnail, layer_stats, cfg, line_ending
                            )
                            return
                        continue
                    last_yielded = cur_line
                    yield cur_line
                    continue

                if c0 == "G" and (
                    stripped[:3] in ("G1 ", "G0 ", "G2 ", "G3 ")
                    or (
                        len(stripped) >= 2
                        and stripped[1] in ("0", "1", "2", "3")
                        and (len(stripped) == 2 or stripped[2] in ("\t", "\r", "\n", ";"))
                    )
                ):
                    code_part = cur_line[: cur_line.find(";")] if ";" in cur_line else cur_line
                    if has_offset:
                        space_e_pos = code_part.find(" E")
                        has_e = (
                            space_e_pos >= 0
                            or " e" in code_part
                            or "\tE" in code_part
                            or "\te" in code_part
                        )
                        if has_e:
                            out_line = _shift_e_token_fast(
                                cur_line, code_part, e_offset, space_e_pos
                            )
                            if out_line is None:
                                fallback_line = cur_line
                                break
                            last_e_line = cur_line
                            if local_g92_mode:
                                state.needs_m82_resync = True
                        else:
                            valid, _ = _validate_fast_motion_params(code_part)
                            if not valid:
                                fallback_line = cur_line
                                break
                            out_line = cur_line
                        if "X" in code_part or "x" in code_part:
                            last_x_line = cur_line
                        if "Y" in code_part or "y" in code_part:
                            last_y_line = cur_line
                        last_yielded = out_line
                        yield out_line
                        continue
                    if needs_rel_e_track:
                        valid, rel_e_val = _validate_fast_motion_params(code_part, need_e=True)
                        if not valid:
                            fallback_line = cur_line
                            break
                        if rel_e_val is not None:
                            rel_e_accum += rel_e_val
                    else:
                        valid, _ = _validate_fast_motion_params(code_part)
                        if not valid:
                            fallback_line = cur_line
                            break
                    if "X" in code_part or "x" in code_part:
                        last_x_line = cur_line
                    if "Y" in code_part or "y" in code_part:
                        last_y_line = cur_line
                    if is_abs_e and (
                        " E" in code_part
                        or " e" in code_part
                        or "\tE" in code_part
                        or "\te" in code_part
                    ):
                        last_e_line = cur_line
                    last_yielded = cur_line
                    yield cur_line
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
                    last_yielded = cur_line
                    yield cur_line
                    continue

                fallback_line = cur_line
                break

            if fallback_line is None:
                continue
            raw_line = fallback_line
            _flush_lazy_motion_state(state, last_x_line, last_y_line, last_e_line, rel_e_accum)
            last_x_line = None
            last_y_line = None
            last_e_line = None
            rel_e_accum = 0.0
        elif layer_idx >= 0 and not state.xyz_relative:
            if not raw_line:
                yield raw_line
                continue
            if first_ch == "G":
                stripped = raw_line
                c0 = "G"
            else:
                stripped = raw_line.lstrip() if first_ch.isspace() else raw_line
                if not stripped:
                    last_yielded = raw_line
                    yield raw_line
                    continue
                c0 = stripped[0]
            if c0 != ";":
                if target_mult is not None:
                    if c0 == "G" and stripped[:3] in ("G1 ", "G2 ", "G3 "):
                        out_line = _rewrite_target_move_fast(
                            raw_line,
                            2 if first_ch == "G" else len(raw_line) - len(stripped) + 2,
                            state,
                            target_mult,
                            local_g92_mode,
                            counters,
                            is_arc_cmd=stripped[1] != "1",
                        )
                        if out_line is not None:
                            last_yielded = out_line
                            yield out_line
                            continue
                    elif not (
                        c0 in ("G", "g", "N", "n")
                        or (c0 in ("M", "m") and len(stripped) >= 2 and stripped[1] in ("8", "0"))
                    ):
                        last_yielded = raw_line
                        yield raw_line
                        continue
                elif c0 == "G" and (
                    stripped[:3] in ("G1 ", "G0 ", "G2 ", "G3 ")
                    or (
                        len(stripped) >= 2
                        and stripped[1] in ("0", "1", "2", "3")
                        and (len(stripped) == 2 or stripped[2] in ("\t", "\r", "\n", ";"))
                    )
                ):
                    code_part = raw_line[: raw_line.find(";")] if ";" in raw_line else raw_line
                    out_line = raw_line
                    has_e = False
                    valid = True
                    rel_e_val = None
                    if state.extrusion_mode is abs_mode:
                        space_e_pos = code_part.find(" E")
                        has_e = (
                            space_e_pos >= 0
                            or " e" in code_part
                            or "\tE" in code_part
                            or "\te" in code_part
                        )
                        if has_e:
                            e_offset = state.out_e - state.in_e
                            if e_offset > 1e-6 or e_offset < -1e-6:
                                out_line = _shift_e_token_fast(
                                    raw_line, code_part, e_offset, space_e_pos
                                )
                                valid = out_line is not None
                                if valid and local_g92_mode:
                                    state.needs_m82_resync = True
                            else:
                                valid, _ = _validate_fast_motion_params(code_part)
                        else:
                            valid, _ = _validate_fast_motion_params(code_part)
                    else:
                        needs_rel_e_track = not (
                            layer_idx < num_layers and layer_idx > last_absolute_e_layer
                        )
                        if needs_rel_e_track:
                            valid, rel_e_val = _validate_fast_motion_params(code_part, need_e=True)
                        else:
                            valid, _ = _validate_fast_motion_params(code_part)
                    if valid and out_line is not None:
                        if rel_e_val is not None:
                            rel_e_accum += rel_e_val
                        if "X" in code_part or "x" in code_part:
                            last_x_line = raw_line
                        if "Y" in code_part or "y" in code_part:
                            last_y_line = raw_line
                        if has_e:
                            last_e_line = raw_line
                        last_yielded = out_line
                        yield out_line
                        continue
                else:
                    needs_parse = (
                        c0 in ("N", "n")
                        or (c0 in ("M", "m") and len(stripped) >= 2 and stripped[1] in ("8", "0"))
                        or (
                            c0 in ("G", "g")
                            and (c0 == "g" or (len(stripped) >= 2 and stripped[1] in ("9", "0")))
                        )
                    )
                    if not needs_parse:
                        last_yielded = raw_line
                        yield raw_line
                        continue

            _flush_lazy_motion_state(state, last_x_line, last_y_line, last_e_line, rel_e_accum)
            last_x_line = None
            last_y_line = None
            last_e_line = None
            rel_e_accum = 0.0

        parsed = parse_line(raw_line)

        if _should_flush_local_g92(parsed, state, cfg, effective_target_solid):
            resync_line = f"G92 E{_norm_zero(state.in_e):.5f}{line_ending}"
            last_yielded = resync_line
            yield resync_line
            state.out_e = state.in_e
            state.needs_m82_resync = False
            if counters is not None:
                counters.g92_resyncs_emitted += 1

        if parsed.is_layer_change:
            if not sentinel_emitted:
                last_yielded = sentinel_line
                yield sentinel_line
                sentinel_emitted = True
            layer_idx += 1
            machine.on_layer_change()
            current_layer_mult = flagged_map.get(layer_idx)
            target_mult = None
            last_yielded = raw_line
            yield raw_line
            if cfg.emit_debug_comments:
                dbg_line = _format_debug_comment(
                    layer_idx, layer_stats, current_layer_mult, line_ending
                )
                last_yielded = dbg_line
                yield dbg_line
            if _can_enter_tail_passthrough(
                layer_idx,
                max_flagged_layer,
                last_absolute_e_layer,
                num_layers,
                state,
            ):
                yield from _emit_tail_passthrough(
                    line_iter, layer_idx, in_thumbnail, layer_stats, cfg, line_ending
                )
                return
            continue

        cmd = parsed.command
        if cmd is None:
            if layer_idx >= 0:
                machine.apply_comment_directives(parsed)
                target_mult = (
                    current_layer_mult
                    if (
                        current_layer_mult is not None
                        and not state.in_wipe
                        and state.current_type in effective_target_solid
                    )
                    else None
                )
            if raw_line:
                last_yielded = raw_line
            yield raw_line
            if layer_idx == -1 and parsed.is_header_block_end and not sentinel_emitted:
                last_yielded = sentinel_line
                yield sentinel_line
                sentinel_emitted = True
            continue

        params = parsed.params

        if cmd in MOTION_COMMANDS:
            step = machine.apply_motion(cmd, params, pre_layer=(layer_idx == -1))

            if layer_idx == -1:
                last_yielded = raw_line
                yield raw_line
                continue

            new_code = parsed.code
            modified = False

            if step.has_e:
                scale = (
                    current_layer_mult
                    if (
                        not state.in_wipe
                        and current_layer_mult is not None
                        and state.current_type in effective_target_solid
                        and step.is_extruding_xy
                    )
                    else 1.0
                )
                if scale != 1.0 and counters is not None:
                    counters.moves_flow_scaled += 1

                new_delta = step.delta_e * scale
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
                    and abs(state.out_e - step.e_val) > 1e-6
                ):
                    new_code = _replace_param_token(new_code, "E", f"{_norm_zero(emitted_e):.5f}")
                    modified = True

            if modified:
                out_ln = f"{new_code}{parsed.comment}{parsed.newline}"
                last_yielded = out_ln
                yield out_ln
            else:
                last_yielded = raw_line
                yield raw_line
            continue

        if machine.apply_modal_or_reset(cmd, params):
            last_yielded = raw_line
            yield raw_line
            if cmd == "G92" and _can_enter_tail_passthrough(
                layer_idx,
                max_flagged_layer,
                last_absolute_e_layer,
                num_layers,
                state,
            ):
                yield from _emit_tail_passthrough(
                    line_iter, layer_idx, in_thumbnail, layer_stats, cfg, line_ending
                )
                return
            continue

        last_yielded = raw_line
        yield raw_line

    if local_g92_mode and state.extrusion_mode is ExtrusionMode.ABSOLUTE and state.needs_m82_resync:
        _flush_lazy_motion_state(state, last_x_line, last_y_line, last_e_line, rel_e_accum)
        if last_yielded and not last_yielded.endswith(("\n", "\r")):
            yield line_ending
        yield f"G92 E{_norm_zero(state.in_e):.5f}{line_ending}"
        state.out_e = state.in_e
        state.needs_m82_resync = False
        if counters is not None:
            counters.g92_resyncs_emitted += 1
