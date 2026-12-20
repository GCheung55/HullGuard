"""Dialect-safe G-code lexer and shared motion state helpers for HullGuard."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import NamedTuple

from hullguard.models import ExtrusionMode, RewriteState

FLOAT_PATTERN = r"[+-]?(?:\d+\.?\d*|\.\d+)"
MOTION_COMMANDS: frozenset[str] = frozenset({"G0", "G1", "G2", "G3"})
EXTRUDING_COMMANDS: frozenset[str] = frozenset({"G1", "G2", "G3"})
ARC_COMMANDS: frozenset[str] = frozenset({"G2", "G3"})

_LAYER_CHANGE_RE = re.compile(r"^;\s*(?:LAYER_CHANGE|CHANGE_LAYER)\b")
_Z_HEIGHT_RE = re.compile(rf"^;\s*(?:Z|Z_HEIGHT)\s*:\s*({FLOAT_PATTERN})")
_LAYER_HEIGHT_RE = re.compile(rf"^;\s*(?:HEIGHT|LAYER_HEIGHT)\s*:\s*({FLOAT_PATTERN})")
_FEATURE_TYPE_RE = re.compile(r"^;\s*(?:TYPE|FEATURE)\s*:\s*(.+?)\s*$")
_WIPE_START_RE = re.compile(r"^;\s*WIPE_START\b")
_WIPE_END_RE = re.compile(r"^;\s*WIPE_END\b")
_BOUNDARY_RESET_RE = re.compile(r"^;\s*(?:CP TOOLCHANGE START|EXECUTABLE_BLOCK_END)\b")
_THUMBNAIL_START_RE = re.compile(r"^;\s*(?:THUMBNAIL_BLOCK_START|thumbnail begin)\b")
_THUMBNAIL_END_RE = re.compile(r"^;\s*(?:THUMBNAIL_BLOCK_END|thumbnail end)\b")
_HEADER_BLOCK_END_RE = re.compile(r"^;\s*HEADER_BLOCK_END\b")
_SENTINEL_RE = re.compile(r"^;\s*HULLGUARD_APPLIED\b")

_LINE_NUMBER_RE = re.compile(r"^N\d+$", re.IGNORECASE)
_GM_OPCODE_RE = re.compile(r"^([GM])(\d+)$", re.IGNORECASE)
_T_OPCODE_RE = re.compile(r"^T(\d+)$", re.IGNORECASE)
_CHECKSUM_RE = re.compile(r"\*\d+$")

_PARAM_COMMANDS: frozenset[str] = frozenset({"G0", "G1", "G2", "G3", "G92", "M200"})
_CANONICAL_OPCODES: frozenset[str] = frozenset(
    {
        "G0",
        "G1",
        "G2",
        "G3",
        "G90",
        "G91",
        "G92",
        "M82",
        "M83",
        "M104",
        "M106",
        "M107",
        "M109",
        "M140",
        "M190",
        "M200",
        "M204",
        "T0",
        "T1",
    }
)
_DIRECTIVE_FIRST_CHARS: frozenset[str] = frozenset("TFWLCZHEt")
_EMPTY_PARAMS: Mapping[str, float] = MappingProxyType({})


class ParsedLine(NamedTuple):
    """Structured representation of a single G-code line."""

    raw: str
    code: str
    comment: str
    newline: str
    command: str | None = None
    params: Mapping[str, float] = _EMPTY_PARAMS
    is_layer_change: bool = False
    z_height: float | None = None
    layer_height: float | None = None
    feature_type: str | None = None
    is_wipe_start: bool = False
    is_wipe_end: bool = False
    is_boundary_reset: bool = False
    is_thumbnail_start: bool = False
    is_thumbnail_end: bool = False
    is_header_block_end: bool = False
    is_sentinel: bool = False


def is_thumbnail_start_line(line: str) -> bool:
    """Fast check for thumbnail block start without full tokenization."""
    if not line:
        return False
    first = line[0]
    if first == ";":
        return bool(_THUMBNAIL_START_RE.match(line))
    if not first.isspace():
        return False
    stripped = line.lstrip()
    return stripped.startswith(";") and bool(_THUMBNAIL_START_RE.match(stripped))


def is_thumbnail_end_line(line: str) -> bool:
    """Fast check for thumbnail block end without full tokenization."""
    if not line:
        return False
    first = line[0]
    if first == ";":
        return bool(_THUMBNAIL_END_RE.match(line))
    if not first.isspace():
        return False
    stripped = line.lstrip()
    return stripped.startswith(";") and bool(_THUMBNAIL_END_RE.match(stripped))


def _normalize_opcode(token: str) -> str | None:
    if token in _CANONICAL_OPCODES:
        return token

    gm_match = _GM_OPCODE_RE.match(token)
    if gm_match:
        letter = gm_match.group(1).upper()
        number = int(gm_match.group(2))
        return f"{letter}{number}"

    t_match = _T_OPCODE_RE.match(token)
    if t_match:
        return f"T{int(t_match.group(1))}"

    return None


def parse_line(line: str) -> ParsedLine:
    """Parse a single G-code line into command, parameters, and comment directives."""
    if line.endswith("\n"):
        if len(line) >= 2 and line[-2] == "\r":
            body = line[:-2]
            newline = "\r\n"
        else:
            body = line[:-1]
            newline = "\n"
    else:
        body = line
        newline = ""

    semi_idx = body.find(";")
    if semi_idx >= 0:
        code = body[:semi_idx]
        comment = body[semi_idx:]
    else:
        code = body
        comment = ""

    code_stripped = code.strip()
    if not code_stripped:
        if not comment:
            return ParsedLine(line, code, comment, newline)

        body_comment = comment[1:].lstrip()
        if body_comment and body_comment[0] in _DIRECTIVE_FIRST_CHARS:
            if body_comment.startswith(("TYPE", "FEATURE")):
                ft_match = _FEATURE_TYPE_RE.match(comment)
                if ft_match:
                    return ParsedLine(line, code, comment, newline, feature_type=ft_match.group(1))
            elif body_comment.startswith("WIPE_"):
                if body_comment.startswith("WIPE_START") and _WIPE_START_RE.match(comment):
                    return ParsedLine(line, code, comment, newline, is_wipe_start=True)
                if body_comment.startswith("WIPE_END") and _WIPE_END_RE.match(comment):
                    return ParsedLine(line, code, comment, newline, is_wipe_end=True)
            elif body_comment.startswith(("LAYER_CHANGE", "CHANGE_LAYER")):
                if _LAYER_CHANGE_RE.match(comment):
                    return ParsedLine(line, code, comment, newline, is_layer_change=True)
            elif body_comment[0] == "Z":
                z_match = _Z_HEIGHT_RE.match(comment)
                if z_match:
                    return ParsedLine(
                        line, code, comment, newline, z_height=float(z_match.group(1))
                    )
            elif body_comment.startswith(("HEIGHT", "LAYER_HEIGHT")):
                h_match = _LAYER_HEIGHT_RE.match(comment)
                if h_match:
                    return ParsedLine(
                        line, code, comment, newline, layer_height=float(h_match.group(1))
                    )
            elif body_comment.startswith(("CP TOOLCHANGE START", "EXECUTABLE_BLOCK_END")):
                if _BOUNDARY_RESET_RE.match(comment):
                    return ParsedLine(line, code, comment, newline, is_boundary_reset=True)
            elif body_comment.startswith(("THUMBNAIL_BLOCK_START", "thumbnail begin")):
                if _THUMBNAIL_START_RE.match(comment):
                    return ParsedLine(line, code, comment, newline, is_thumbnail_start=True)
            elif body_comment.startswith(("THUMBNAIL_BLOCK_END", "thumbnail end")):
                if _THUMBNAIL_END_RE.match(comment):
                    return ParsedLine(line, code, comment, newline, is_thumbnail_end=True)
            elif body_comment.startswith("HEADER_BLOCK_END"):
                if _HEADER_BLOCK_END_RE.match(comment):
                    return ParsedLine(line, code, comment, newline, is_header_block_end=True)
            elif body_comment.startswith("HULLGUARD_APPLIED") and _SENTINEL_RE.match(comment):
                return ParsedLine(line, code, comment, newline, is_sentinel=True)

        return ParsedLine(line, code, comment, newline)

    if "*" in code_stripped:
        code_stripped = _CHECKSUM_RE.sub("", code_stripped).strip()

    tokens = code_stripped.split()
    if not tokens:
        return ParsedLine(line, code, comment, newline)

    first_tok = tokens[0]
    if first_tok[0] in ("N", "n") and _LINE_NUMBER_RE.match(first_tok):
        tokens = tokens[1:]
        if not tokens:
            return ParsedLine(line, code, comment, newline)
        first_tok = tokens[0]

    command = first_tok if first_tok in _CANONICAL_OPCODES else _normalize_opcode(first_tok)
    if command in _PARAM_COMMANDS and len(tokens) > 1:
        params: dict[str, float] = {}
        for tok in tokens[1:]:
            if len(tok) < 2 or not tok[0].isalpha():
                raise ValueError(f"Malformed G-code parameter token {tok!r} in line: {line!r}")
            try:
                val = float(tok[1:])
            except ValueError as exc:
                raise ValueError(
                    f"Malformed numeric value in token {tok!r} in line: {line!r}"
                ) from exc
            if not math.isfinite(val):
                raise ValueError(f"Non-finite numeric value in token {tok!r} in line: {line!r}")
            params[tok[0].upper()] = val
        return ParsedLine(line, code, comment, newline, command, params)

    return ParsedLine(line, code, comment, newline, command)


class MotionStep(NamedTuple):
    """Evaluated extrusion and motion flags for a single `G0`-`G3` command."""

    has_e: bool
    e_val: float
    delta_e: float
    has_xy_disp: bool
    is_arc: bool
    is_extruding_xy: bool


def apply_comment_directives(state: RewriteState, parsed: ParsedLine) -> None:
    """Apply feature-type, wipe, and boundary-reset comment directives to `state`."""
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


def apply_modal_or_reset(
    state: RewriteState,
    command: str,
    params: Mapping[str, float],
    *,
    sync_output_e: bool = False,
) -> bool:
    """Apply `M82`/`M83`/`G90`/`G91`/`G92` state transitions; return True if handled."""
    if command == "M82":
        state.extrusion_mode = ExtrusionMode.ABSOLUTE
        state.explicit_e_mode = True
        return True
    if command == "M83":
        state.extrusion_mode = ExtrusionMode.RELATIVE
        state.explicit_e_mode = True
        return True
    if command == "G90":
        state.xyz_relative = False
        if not state.explicit_e_mode:
            state.extrusion_mode = ExtrusionMode.ABSOLUTE
        return True
    if command == "G91":
        state.xyz_relative = True
        if not state.explicit_e_mode:
            state.extrusion_mode = ExtrusionMode.RELATIVE
        return True
    if command == "G92":
        if "E" in params:
            e_reset = params["E"]
            state.in_e = e_reset
            if sync_output_e:
                state.out_e = e_reset
                state.needs_m82_resync = False
        if "X" in params:
            state.cur_x = params["X"]
        if "Y" in params:
            state.cur_y = params["Y"]
        return True
    return False


def apply_motion_xy(state: RewriteState, params: Mapping[str, float]) -> bool:
    """Evaluate XY displacement and update `state.cur_x` / `state.cur_y` on `G0`-`G3`."""
    x_val = params.get("X")
    y_val = params.get("Y")

    if state.xyz_relative:
        has_xy_disp = (x_val is not None and x_val != 0.0) or (y_val is not None and y_val != 0.0)
        if x_val is not None:
            state.cur_x = (state.cur_x if state.cur_x is not None else 0.0) + x_val
        if y_val is not None:
            state.cur_y = (state.cur_y if state.cur_y is not None else 0.0) + y_val
        return has_xy_disp

    has_xy_disp = (x_val is not None and (state.cur_x is None or x_val != state.cur_x)) or (
        y_val is not None and (state.cur_y is None or y_val != state.cur_y)
    )
    if x_val is not None:
        state.cur_x = x_val
    if y_val is not None:
        state.cur_y = y_val
    return has_xy_disp


def apply_motion_step(
    state: RewriteState,
    command: str,
    params: Mapping[str, float],
) -> MotionStep:
    """Update motion state (`in_e`, `cur_x`, `cur_y`) and classify extrusion for `G0`-`G3`."""
    has_e = "E" in params
    e_val = 0.0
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
    is_arc = command in ARC_COMMANDS and ("I" in params or "J" in params or "R" in params)
    is_extruding_xy = (
        command in EXTRUDING_COMMANDS and has_e and delta_e > 0.0 and (is_arc or has_xy_disp)
    )
    return MotionStep(
        has_e=has_e,
        e_val=e_val,
        delta_e=delta_e,
        has_xy_disp=has_xy_disp,
        is_arc=is_arc,
        is_extruding_xy=is_extruding_xy,
    )
