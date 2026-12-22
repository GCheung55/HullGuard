"""Internal G-code interpreter state machine shared across Pass 1 and Pass 2."""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

from hullguard.models import ExtrusionMode, RewriteState
from hullguard.parser import ParsedLine

MOTION_COMMANDS: frozenset[str] = frozenset({"G0", "G1", "G2", "G3"})
EXTRUDING_COMMANDS: frozenset[str] = frozenset({"G1", "G2", "G3"})
ARC_COMMANDS: frozenset[str] = frozenset({"G2", "G3"})


class MotionStep(NamedTuple):
    """Result of evaluating a `G0`-`G3` motion command against interpreter state."""

    has_e: bool
    e_val: float
    delta_e: float
    has_xy_disp: bool
    is_arc: bool
    is_extruding_xy: bool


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


class GCodeStateMachine:
    """Shared modal, coordinate, and directive state machine wrapping `RewriteState`."""

    __slots__ = ("state", "track_output_e")

    def __init__(
        self,
        state: RewriteState | None = None,
        *,
        track_output_e: bool = True,
    ) -> None:
        self.state = state if state is not None else RewriteState()
        self.track_output_e = track_output_e

    def on_layer_change(self) -> None:
        """Reset per-layer feature and wipe tracking on a layer boundary."""
        self.state.current_type = ""
        self.state.in_wipe = False

    def apply_comment_directives(self, parsed: ParsedLine) -> None:
        """Update feature-type, wipe, and boundary state from comment directives."""
        if parsed.feature_type is not None:
            self.state.current_type = parsed.feature_type.casefold()
            self.state.in_wipe = False
        elif parsed.is_wipe_start:
            self.state.in_wipe = True
        elif parsed.is_wipe_end:
            self.state.in_wipe = False
        elif parsed.is_boundary_reset:
            self.state.current_type = ""
            self.state.in_wipe = False

    def apply_modal_or_reset(self, command: str, params: Mapping[str, float]) -> bool:
        """Apply `M82`/`M83`/`G90`/`G91`/`G92` state transitions.

        Returns `True` if `command` was handled, `False` otherwise.
        """
        state = self.state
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
                if self.track_output_e:
                    state.out_e = e_reset
                    state.needs_m82_resync = False
            if "X" in params:
                state.cur_x = params["X"]
            if "Y" in params:
                state.cur_y = params["Y"]
            return True
        return False

    def apply_motion(
        self,
        command: str,
        params: Mapping[str, float],
        *,
        pre_layer: bool = False,
    ) -> MotionStep:
        """Evaluate a `G0`-`G3` move, updating XY and E positions."""
        state = self.state
        x_val = params.get("X")
        y_val = params.get("Y")
        if state.xyz_relative:
            has_xy_disp = (x_val is not None and x_val != 0.0) or (
                y_val is not None and y_val != 0.0
            )
            if x_val is not None:
                state.cur_x = (state.cur_x if state.cur_x is not None else 0.0) + x_val
            if y_val is not None:
                state.cur_y = (state.cur_y if state.cur_y is not None else 0.0) + y_val
        else:
            has_xy_disp = (x_val is not None and (state.cur_x is None or x_val != state.cur_x)) or (
                y_val is not None and (state.cur_y is None or y_val != state.cur_y)
            )
            if x_val is not None:
                state.cur_x = x_val
            if y_val is not None:
                state.cur_y = y_val

        e_param = params.get("E")
        if e_param is not None:
            has_e = True
            e_val = e_param
            if state.extrusion_mode is ExtrusionMode.RELATIVE:
                delta_e = e_val
                state.in_e += e_val
                if pre_layer and self.track_output_e:
                    state.out_e += e_val
            else:
                delta_e = e_val - state.in_e
                state.in_e = e_val
                if pre_layer and self.track_output_e:
                    state.out_e = e_val
        else:
            has_e = False
            e_val = 0.0
            delta_e = 0.0

        is_arc = command in ARC_COMMANDS and ("I" in params or "J" in params or "R" in params)
        is_extruding_xy = (
            command in EXTRUDING_COMMANDS and has_e and delta_e > 0.0 and (is_arc or has_xy_disp)
        )
        return tuple.__new__(
            MotionStep,
            (has_e, e_val, delta_e, has_xy_disp, is_arc, is_extruding_xy),
        )
