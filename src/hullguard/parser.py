"""Dialect-safe G-code lexer and shared motion state helpers for HullGuard."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from hullguard.models import RewriteState

_FLOAT_RE_STR = r"[+-]?(?:\d+\.?\d*|\.\d+)"

_LAYER_CHANGE_RE = re.compile(r"^;\s*(?:LAYER_CHANGE|CHANGE_LAYER)\b")
_Z_HEIGHT_RE = re.compile(rf"^;\s*(?:Z|Z_HEIGHT)\s*:\s*({_FLOAT_RE_STR})")
_LAYER_HEIGHT_RE = re.compile(rf"^;\s*(?:HEIGHT|LAYER_HEIGHT)\s*:\s*({_FLOAT_RE_STR})")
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


@dataclass(frozen=True)
class ParsedLine:
    """Structured representation of a single G-code line."""

    raw: str
    code: str
    comment: str
    newline: str
    command: str | None = None
    params: dict[str, float] = None  # type: ignore[assignment]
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

    def __post_init__(self) -> None:
        if self.params is None:
            object.__setattr__(self, "params", {})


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


def _split_newline(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    return line, ""


def _normalize_opcode(token: str) -> str | None:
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
    body, newline = _split_newline(line)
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
            return ParsedLine(raw=line, code=code, comment=comment, newline=newline)

        z_height: float | None = None
        layer_height: float | None = None
        feature_type: str | None = None

        z_match = _Z_HEIGHT_RE.match(comment)
        if z_match:
            z_height = float(z_match.group(1))

        h_match = _LAYER_HEIGHT_RE.match(comment)
        if h_match:
            layer_height = float(h_match.group(1))

        ft_match = _FEATURE_TYPE_RE.match(comment)
        if ft_match:
            feature_type = ft_match.group(1)

        return ParsedLine(
            raw=line,
            code=code,
            comment=comment,
            newline=newline,
            is_layer_change=bool(_LAYER_CHANGE_RE.match(comment)),
            z_height=z_height,
            layer_height=layer_height,
            feature_type=feature_type,
            is_wipe_start=bool(_WIPE_START_RE.match(comment)),
            is_wipe_end=bool(_WIPE_END_RE.match(comment)),
            is_boundary_reset=bool(_BOUNDARY_RESET_RE.match(comment)),
            is_thumbnail_start=bool(_THUMBNAIL_START_RE.match(comment)),
            is_thumbnail_end=bool(_THUMBNAIL_END_RE.match(comment)),
            is_header_block_end=bool(_HEADER_BLOCK_END_RE.match(comment)),
            is_sentinel=bool(_SENTINEL_RE.match(comment)),
        )

    clean_code = _CHECKSUM_RE.sub("", code_stripped).strip()
    tokens = clean_code.split()
    if tokens and _LINE_NUMBER_RE.match(tokens[0]):
        tokens = tokens[1:]

    if not tokens:
        return ParsedLine(raw=line, code=code, comment=comment, newline=newline)

    command = _normalize_opcode(tokens[0])
    params: dict[str, float] = {}
    if command in _PARAM_COMMANDS:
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

    return ParsedLine(
        raw=line,
        code=code,
        comment=comment,
        newline=newline,
        command=command,
        params=params,
    )


def apply_motion_xy(state: RewriteState, params: dict[str, float]) -> bool:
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
