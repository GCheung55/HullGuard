"""Dedicated unit tests for the internal G-code state machine."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import hullguard
from hullguard.models import ExtrusionMode, RewriteState
from hullguard.parser import FLOAT_PATTERN, parse_line
from hullguard.state import (
    ARC_COMMANDS,
    EXTRUDING_COMMANDS,
    MOTION_COMMANDS,
    GCodeStateMachine,
    MotionStep,
)


def test_command_constant_sets() -> None:
    assert set(MOTION_COMMANDS) == {"G0", "G1", "G2", "G3"}
    assert set(EXTRUDING_COMMANDS) == {"G1", "G2", "G3"}
    assert set(ARC_COMMANDS) == {"G2", "G3"}


def test_parser_is_stateless_and_exports_float_pattern() -> None:
    parser_path = Path(__file__).resolve().parents[1] / "src" / "hullguard" / "parser.py"
    tree = ast.parse(parser_path.read_text(encoding="utf-8"))
    imported_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            for alias in node.names:
                imported_names.add(alias.name)
    assert "RewriteState" not in imported_names
    assert FLOAT_PATTERN == r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
    assert "GCodeStateMachine" not in hullguard.__all__
    assert "MotionStep" not in hullguard.__all__


class TestModalAndResetTransitions:
    def test_m82_and_m83_set_explicit_extrusion_mode(self) -> None:
        machine = GCodeStateMachine()
        assert machine.state.extrusion_mode is ExtrusionMode.ABSOLUTE
        assert machine.state.explicit_e_mode is False

        assert machine.apply_modal_or_reset("M83", {}) is True
        assert machine.state.extrusion_mode is ExtrusionMode.RELATIVE
        assert machine.state.explicit_e_mode is True

        assert machine.apply_modal_or_reset("M82", {}) is True
        assert machine.state.extrusion_mode is ExtrusionMode.ABSOLUTE
        assert machine.state.explicit_e_mode is True

    def test_g90_and_g91_affect_e_mode_only_when_not_explicit(self) -> None:
        machine = GCodeStateMachine()

        # Without M82/M83, G91 switches both XYZ and E to relative
        assert machine.apply_modal_or_reset("G91", {}) is True
        assert machine.state.xyz_relative is True
        assert machine.state.extrusion_mode is ExtrusionMode.RELATIVE

        # G90 switches both back to absolute
        assert machine.apply_modal_or_reset("G90", {}) is True
        assert machine.state.xyz_relative is False
        assert machine.state.extrusion_mode is ExtrusionMode.ABSOLUTE

        # After explicit M82, G91 only changes xyz_relative
        machine.apply_modal_or_reset("M82", {})
        machine.apply_modal_or_reset("G91", {})
        assert machine.state.xyz_relative is True
        assert machine.state.extrusion_mode is ExtrusionMode.ABSOLUTE

        # After explicit M83, G90 only changes xyz_relative
        machine.apply_modal_or_reset("M83", {})
        machine.apply_modal_or_reset("G90", {})
        assert machine.state.xyz_relative is False
        assert machine.state.extrusion_mode is ExtrusionMode.RELATIVE

    def test_g92_with_track_output_e_true_resets_out_e_and_resync_flag(self) -> None:
        state = RewriteState(in_e=12.5, out_e=11.0, needs_m82_resync=True, cur_x=5.0, cur_y=6.0)
        machine = GCodeStateMachine(state=state, track_output_e=True)

        assert machine.apply_modal_or_reset("G92", {"E": 0.0, "X": 1.0, "Y": 2.0}) is True
        assert state.in_e == 0.0
        assert state.out_e == 0.0
        assert state.needs_m82_resync is False
        assert state.cur_x == 1.0
        assert state.cur_y == 2.0

    def test_g92_with_track_output_e_false_does_not_mutate_pass2_fields(self) -> None:
        state = RewriteState(in_e=12.5, out_e=9.25, needs_m82_resync=True, cur_x=5.0, cur_y=6.0)
        machine = GCodeStateMachine(state=state, track_output_e=False)

        assert machine.apply_modal_or_reset("G92", {"E": 0.0, "X": 3.0}) is True
        assert state.in_e == 0.0
        assert state.out_e == 9.25
        assert state.needs_m82_resync is True
        assert state.cur_x == 3.0
        assert state.cur_y == 6.0

    def test_unhandled_command_returns_false(self) -> None:
        machine = GCodeStateMachine()
        assert machine.apply_modal_or_reset("M200", {"D": 1.75}) is False
        assert machine.apply_modal_or_reset("G1", {"X": 10.0}) is False


class TestCommentDirectivesAndLayerReset:
    def test_feature_type_wipe_boundary_and_layer_change(self) -> None:
        machine = GCodeStateMachine()

        machine.apply_comment_directives(parse_line(";TYPE:Internal solid infill\n"))
        assert machine.state.current_type == "internal solid infill"
        assert machine.state.in_wipe is False

        machine.apply_comment_directives(parse_line(";WIPE_START\n"))
        assert machine.state.in_wipe is True
        assert machine.state.current_type == "internal solid infill"

        # New feature type clears wipe state
        machine.apply_comment_directives(parse_line(";FEATURE:Outer wall\n"))
        assert machine.state.current_type == "outer wall"
        assert machine.state.in_wipe is False

        machine.apply_comment_directives(parse_line(";WIPE_START\n"))
        assert machine.state.in_wipe is True
        machine.apply_comment_directives(parse_line(";WIPE_END\n"))
        assert machine.state.in_wipe is False

        # Boundary reset clears both current_type and in_wipe
        machine.apply_comment_directives(parse_line(";WIPE_START\n"))
        machine.apply_comment_directives(parse_line(";CP TOOLCHANGE START\n"))
        assert machine.state.current_type == ""
        assert machine.state.in_wipe is False

        # Layer change clears both current_type and in_wipe
        machine.apply_comment_directives(parse_line(";TYPE:Top surface\n"))
        machine.apply_comment_directives(parse_line(";WIPE_START\n"))
        machine.on_layer_change()
        assert machine.state.current_type == ""
        assert machine.state.in_wipe is False


class TestMotionEvaluation:
    def test_absolute_and_relative_xyz_motion_displacement(self) -> None:
        machine = GCodeStateMachine(track_output_e=False)
        machine.apply_modal_or_reset("M83", {})
        # First move from unknown XY counts as displacement
        assert machine.apply_motion("G1", {"X": 10.0, "Y": 20.0, "E": 0.5}).is_extruding_xy is True
        assert machine.state.cur_x == 10.0
        assert machine.state.cur_y == 20.0

        # Same absolute coordinates -> no displacement
        assert machine.apply_motion("G1", {"X": 10.0, "Y": 20.0, "E": 0.5}).is_extruding_xy is False

        # Switch to relative XYZ
        machine.apply_modal_or_reset("G91", {})
        assert machine.apply_motion("G1", {"X": 0.0, "Y": 0.0, "E": 0.5}).is_extruding_xy is False
        assert machine.apply_motion("G1", {"X": 2.5, "E": 0.5}).is_extruding_xy is True
        assert machine.state.cur_x == pytest.approx(12.5)
        assert machine.state.cur_y == pytest.approx(20.0)

    def test_g0_g1_absolute_and_relative_extrusion(self) -> None:
        machine = GCodeStateMachine(track_output_e=False)
        machine.apply_modal_or_reset("M82", {})

        # G0 is never an extruding command even with E > 0 and XY displacement
        step_g0 = machine.apply_motion("G0", {"X": 10.0, "Y": 10.0, "E": 1.0})
        assert step_g0 == MotionStep(
            has_e=True,
            e_val=1.0,
            delta_e=1.0,
            is_extruding_xy=False,
        )
        assert machine.state.in_e == pytest.approx(1.0)

        # G1 with positive delta_e and XY displacement
        step_g1 = machine.apply_motion("G1", {"X": 20.0, "E": 2.5})
        assert step_g1.delta_e == pytest.approx(1.5)
        assert step_g1.is_extruding_xy is True
        assert machine.state.in_e == pytest.approx(2.5)

        # Retraction (delta_e < 0) is not extruding
        step_retract = machine.apply_motion("G1", {"X": 25.0, "E": 2.0})
        assert step_retract.delta_e == pytest.approx(-0.5)
        assert step_retract.is_extruding_xy is False

        # Relative E mode
        machine.apply_modal_or_reset("M83", {})
        step_rel = machine.apply_motion("G1", {"Y": 15.0, "E": 0.75})
        assert step_rel.delta_e == pytest.approx(0.75)
        assert step_rel.is_extruding_xy is True
        assert machine.state.in_e == pytest.approx(2.75)

    def test_arc_commands_g2_and_g3(self) -> None:
        machine = GCodeStateMachine(track_output_e=False)
        machine.apply_modal_or_reset("M83", {})
        machine.apply_motion("G0", {"X": 10.0, "Y": 10.0})
        assert machine.state.cur_x == 10.0
        assert machine.state.cur_y == 10.0

        # Full-circle arc returns to same XY (zero XY disp) but has I/J -> extruding XY
        step_ij = machine.apply_motion("G2", {"X": 10.0, "Y": 10.0, "I": 2.0, "J": 0.0, "E": 0.5})
        assert step_ij.has_e is True
        assert step_ij.e_val == pytest.approx(0.5)
        assert step_ij.delta_e == pytest.approx(0.5)
        assert step_ij.is_extruding_xy is True
        assert machine.state.cur_x == 10.0
        assert machine.state.cur_y == 10.0

        # Arc specified with R parameter
        step_r = machine.apply_motion("G3", {"X": 10.0, "Y": 10.0, "R": 2.0, "E": 0.5})
        assert step_r.has_e is True
        assert step_r.e_val == pytest.approx(0.5)
        assert step_r.delta_e == pytest.approx(0.5)
        assert step_r.is_extruding_xy is True
        assert machine.state.cur_x == 10.0
        assert machine.state.cur_y == 10.0

        # G2 without I/J/R and no XY displacement -> not extruding XY
        step_no_arc = machine.apply_motion("G2", {"X": 10.0, "Y": 10.0, "E": 0.5})
        assert step_no_arc.has_e is True
        assert step_no_arc.e_val == pytest.approx(0.5)
        assert step_no_arc.delta_e == pytest.approx(0.5)
        assert step_no_arc.is_extruding_xy is False
        assert machine.state.cur_x == 10.0
        assert machine.state.cur_y == 10.0

    def test_pre_layer_moves_sync_out_e_only_when_tracking_output_e(self) -> None:
        # Pass 2 (track_output_e=True) in absolute mode
        m_abs = GCodeStateMachine(track_output_e=True)
        m_abs.apply_modal_or_reset("M82", {})
        m_abs.apply_motion("G1", {"X": 5.0, "E": 3.0}, pre_layer=True)
        assert m_abs.state.in_e == pytest.approx(3.0)
        assert m_abs.state.out_e == pytest.approx(3.0)

        # In-layer move does not directly mutate out_e (left to Pass 2 flow scaling)
        m_abs.apply_motion("G1", {"X": 10.0, "E": 5.0}, pre_layer=False)
        assert m_abs.state.in_e == pytest.approx(5.0)
        assert m_abs.state.out_e == pytest.approx(3.0)

        # Pass 2 (track_output_e=True) in relative mode
        m_rel = GCodeStateMachine(track_output_e=True)
        m_rel.apply_modal_or_reset("M83", {})
        m_rel.apply_motion("G1", {"X": 5.0, "E": 1.25}, pre_layer=True)
        m_rel.apply_motion("G1", {"X": 10.0, "E": 0.75}, pre_layer=True)
        assert m_rel.state.in_e == pytest.approx(2.0)
        assert m_rel.state.out_e == pytest.approx(2.0)

        # Pass 1 (track_output_e=False) never mutates out_e even on pre-layer moves
        m_pass1 = GCodeStateMachine(track_output_e=False)
        m_pass1.apply_modal_or_reset("M82", {})
        m_pass1.apply_motion("G1", {"X": 5.0, "E": 4.0}, pre_layer=True)
        assert m_pass1.state.in_e == pytest.approx(4.0)
        assert m_pass1.state.out_e == pytest.approx(0.0)

    def test_motion_step_namedtuple_contract_and_immutability(self) -> None:
        assert MotionStep._fields == (
            "has_e",
            "e_val",
            "delta_e",
            "is_extruding_xy",
        )
        machine = GCodeStateMachine(track_output_e=False)
        step = machine.apply_motion("G1", {"X": 1.0, "Y": 2.0, "E": 0.5})
        assert isinstance(step, MotionStep)
        assert isinstance(step, tuple)
        expected = MotionStep(
            has_e=True,
            e_val=0.5,
            delta_e=0.5,
            is_extruding_xy=True,
        )
        assert step == expected
        with pytest.raises(AttributeError):
            step.has_e = False  # type: ignore[misc]

    def test_apply_motion_inlined_relative_and_partial_xy_updates(self) -> None:
        # Relative XYZ starting from unknown cur_x/cur_y
        machine = GCodeStateMachine(track_output_e=False)
        machine.apply_modal_or_reset("G91", {})
        step_x = machine.apply_motion("G1", {"X": 2.0, "E": 0.5})
        assert step_x.is_extruding_xy is True
        assert machine.state.cur_x == pytest.approx(2.0)
        assert machine.state.cur_y is None

        step_y = machine.apply_motion("G1", {"Y": -1.5, "E": 0.25})
        assert step_y.is_extruding_xy is True
        assert machine.state.cur_y == pytest.approx(-1.5)

        step_zero = machine.apply_motion("G1", {"X": 0.0, "Y": 0.0, "E": 0.1})
        assert step_zero.is_extruding_xy is False

        step_no_xy = machine.apply_motion("G1", {"E": 0.1})
        assert step_no_xy.is_extruding_xy is False

        # Empty and partial Y-only updates from unknown coordinates
        partial = GCodeStateMachine(track_output_e=False)
        partial.apply_modal_or_reset("M83", {})
        step_empty = partial.apply_motion("G0", {})
        assert step_empty.has_e is False
        assert step_empty.is_extruding_xy is False
        assert partial.state.cur_x is None
        assert partial.state.cur_y is None
        assert partial.apply_motion("G1", {"E": 0.1}).is_extruding_xy is False
        assert partial.apply_motion("G1", {"Y": 5.0, "E": 0.1}).is_extruding_xy is True
        assert partial.state.cur_x is None
        assert partial.state.cur_y == pytest.approx(5.0)
        partial.apply_modal_or_reset("G91", {})
        assert partial.apply_motion("G1", {"Y": 1.0, "E": 0.1}).is_extruding_xy is True
        assert partial.state.cur_x is None
        assert partial.state.cur_y == pytest.approx(6.0)
