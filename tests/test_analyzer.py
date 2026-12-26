"""Unit tests for HullGuard Slice 2: G-code lexer and Pass-1 streaming analyzer."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from hullguard import (
    HullGuardConfig,
    ParsedLine,
    PipelineStatus,
    analyze_stream,
    parse_line,
    process_gcode_file,
    rewrite_stream,
)
from hullguard.analyzer import analyze_stream_with_header
from hullguard.parser import _normalize_opcode, is_thumbnail_end_line, is_thumbnail_start_line
from tests._helpers import FIXTURES_DIR


class TestParseLine:
    def test_motion_opcodes_zero_padding_case_and_line_numbers(self) -> None:
        p0 = parse_line("N10 g00 X10.5 y-2.25 F6000*42 ; travel\r\n")
        assert p0.command == "G0"
        assert p0.params == {"X": 10.5, "Y": -2.25, "F": 6000.0}
        assert p0.comment == "; travel"
        assert p0.newline == "\r\n"

        p1 = parse_line("g01 X10 Y20 E.5\n")
        assert p1.command == "G1"
        assert p1.params == {"X": 10.0, "Y": 20.0, "E": 0.5}
        assert p1.newline == "\n"

        p2 = parse_line("G02 X0 Y0 I-5 J0 E-.5")
        assert p2.command == "G2"
        assert p2.params == {"X": 0.0, "Y": 0.0, "I": -5.0, "J": 0.0, "E": -0.5}
        assert p2.newline == ""

        p3 = parse_line("G03 X5 Y5 R2.5 E1.0")
        assert p3.command == "G3"
        assert p3.params["R"] == 2.5

    def test_mode_and_toolchange_opcodes(self) -> None:
        assert parse_line("m082\n").command == "M82"
        assert parse_line("M083\n").command == "M83"
        assert parse_line("G090\n").command == "G90"
        assert parse_line("g091\n").command == "G91"
        assert parse_line("G092 E12.5 X0 Y0\n").command == "G92"
        assert parse_line("M0200 D1.75\n").command == "M200"
        assert parse_line("t1 ; select tool 1\n").command == "T1"
        assert parse_line("T-1 ; unload\n").command is None

        m104 = parse_line("M104 S210 T1\n")
        assert m104.command == "M104"
        assert m104.params == {}

    @pytest.mark.parametrize(
        "bad_line",
        [
            "G1 X10 Eabc\n",
            "G1 X10 Enan\n",
            "G1 X10 Einf\n",
            "G1 X10 E-inf\n",
            "G1 X10 E\n",
            "G92 123\n",
            "M200 Dbad\n",
        ],
    )
    def test_malformed_numeric_tokens_raise_value_error(self, bad_line: str) -> None:
        with pytest.raises(ValueError):
            parse_line(bad_line)

    def test_klipper_and_bambu_comment_directives(self) -> None:
        assert parse_line(";LAYER_CHANGE\n").is_layer_change is True
        assert parse_line("; CHANGE_LAYER\n").is_layer_change is True
        assert parse_line(";Z:1.2\n").z_height == 1.2
        assert parse_line("; Z_HEIGHT: 0.45\n").z_height == 0.45
        assert parse_line(";HEIGHT:0.2\n").layer_height == 0.2
        assert parse_line("; LAYER_HEIGHT: 0.16\n").layer_height == 0.16
        assert parse_line(";TYPE:Internal solid infill\n").feature_type == "Internal solid infill"
        assert parse_line("; FEATURE: Wall outer  \n").feature_type == "Wall outer"
        assert parse_line(";WIPE_START\n").is_wipe_start is True
        assert parse_line("; WIPE_END\n").is_wipe_end is True
        assert parse_line(";WIPE_START\n").is_boundary_reset is False
        assert parse_line("; WIPE_END\n").is_boundary_reset is False
        assert parse_line("; CP TOOLCHANGE START\n").is_boundary_reset is True
        assert parse_line("; EXECUTABLE_BLOCK_END\n").is_boundary_reset is True
        assert parse_line("; HEADER_BLOCK_END\n").is_header_block_end is True
        assert parse_line("; HULLGUARD_APPLIED v1.0.0 cfg=deadbeef\n").is_sentinel is True
        assert parse_line("; THUMBNAIL_BLOCK_START\n").is_thumbnail_start is True
        assert parse_line("; thumbnail begin 16x16 64\n").is_thumbnail_start is True
        assert parse_line("; THUMBNAIL_BLOCK_END\n").is_thumbnail_end is True
        assert parse_line("; thumbnail end\n").is_thumbnail_end is True

    def test_parsed_line_immutability_and_default_params(self) -> None:
        direct = ParsedLine(raw=";\n", code="", comment=";", newline="\n")
        parsed = parse_line("M83\n")
        blank = parse_line("\n")

        assert direct.params == {}
        assert parsed.params == {}
        assert blank.params == {}

        with pytest.raises(AttributeError):
            parsed.command = "M82"  # type: ignore[misc]

        with pytest.raises(TypeError):
            parsed.params["X"] = 1.0  # type: ignore[index]

        with pytest.raises(TypeError):
            direct.params["E"] = 2.0  # type: ignore[index]

        # Mutating params on a param-bearing line must not affect subsequent calls.
        p1 = parse_line("G1 X1.0\n")
        p2 = parse_line("G1 X2.0\n")
        assert p1.params == {"X": 1.0}
        assert p2.params == {"X": 2.0}
        assert p1.params is not p2.params

    @pytest.mark.parametrize(
        "comment_line",
        [
            "\n",
            "   \r\n",
            ";\n",
            ";   \t  \n",
            "; generated by OrcaSlicer\n",
            "; filament_diameter = 1.75\n",
            "; --- section divider ---\n",
            "; TYPE_NOT_A_DIRECTIVE\n",
            "; FEATURE_EXTRA\n",
            "; WIPE_START2\n",
            "; WIPE_END_EXTRA\n",
            "; WIPE_OTHER\n",
            "; LAYER_CHANGE_EXTRA\n",
            "; Zebra crossing\n",
            "; Z_OTHER: 1.0\n",
            "; HEIGHT_OFFSET\n",
            "; CP TOOLCHANGE STARTUP\n",
            "; THUMBNAIL_BLOCK_STARTING\n",
            "; THUMBNAIL_BLOCK_ENDING\n",
            "; HEADER_BLOCK_ENDING\n",
            "; HULLGUARD_APPLIED_EXTRA\n",
        ],
    )
    def test_non_directive_and_near_miss_comments(self, comment_line: str) -> None:
        parsed = parse_line(comment_line)
        assert parsed.command is None
        assert parsed.params == {}
        assert parsed.is_layer_change is False
        assert parsed.z_height is None
        assert parsed.layer_height is None
        assert parsed.feature_type is None
        assert parsed.is_wipe_start is False
        assert parsed.is_wipe_end is False
        assert parsed.is_boundary_reset is False
        assert parsed.is_thumbnail_start is False
        assert parsed.is_thumbnail_end is False
        assert parsed.is_header_block_end is False
        assert parsed.is_sentinel is False

    def test_directive_whitespace_crlf_eof_and_inline_comments(self) -> None:
        p_feat = parse_line(" \t ;   FEATURE: Wall outer   \r\n")
        assert p_feat.feature_type == "Wall outer"
        assert p_feat.newline == "\r\n"

        p_z = parse_line("  ;   Z_HEIGHT :  0.45")
        assert p_z.z_height == 0.45
        assert p_z.newline == ""

        p_h = parse_line(";\tLAYER_HEIGHT : 0.16\r\n")
        assert p_h.layer_height == 0.16
        assert p_h.newline == "\r\n"

        # Inline comments on code lines must not be parsed as comment directives.
        p_inline = parse_line("G1 X10 Y20 E0.5 ; TYPE:Wall outer\n")
        assert p_inline.command == "G1"
        assert p_inline.params == {"X": 10.0, "Y": 20.0, "E": 0.5}
        assert p_inline.comment == "; TYPE:Wall outer"
        assert p_inline.feature_type is None

    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            (";TYPE:Internal solid infill\n", "Internal solid infill"),
            (";FEATURE:Outer wall\n", "Outer wall"),
            (" ;  TYPE : \t Top surface  \t \r\n", "Top surface"),
            ("; FEATURE:\tBridge infill   \n", "Bridge infill"),
            (";TYPE:\n", None),
            (" ;TYPE:    \n", None),
            (";FEATURE: \t  \r\n", None),
            (" ; FEATURE :   ", None),
        ],
    )
    def test_feature_type_trimming_and_empty_values(self, line: str, expected: str | None) -> None:
        assert parse_line(line).feature_type == expected

    def test_feature_type_long_whitespace_linear_time(self) -> None:
        expected = "a" + (" " * 20_000) + "x"
        payload = f";TYPE:{expected}\n"
        start = time.perf_counter()
        parsed = parse_line(payload)
        elapsed = time.perf_counter() - start
        assert parsed.feature_type == expected
        assert elapsed < 0.2

    def test_checksums_line_numbers_and_canonical_opcodes(self) -> None:
        # Standalone checksum or line number yields no command.
        assert parse_line("*42\n").command is None
        assert parse_line("N10\n").command is None
        assert parse_line("n99 *12 ; empty\n").command is None
        assert parse_line("N10X\n").command is None

        # Lowercase line number with checksum and canonical opcode.
        p_ln = parse_line("n42 G1 X1.5 Y2.5 E0.1*77\n")
        assert p_ln.command == "G1"
        assert p_ln.params == {"X": 1.5, "Y": 2.5, "E": 0.1}

        # Parameterless param command returns empty params.
        p_bare_g1 = parse_line("G1\n")
        assert p_bare_g1.command == "G1"
        assert p_bare_g1.params == {}

        # All canonical fast-path opcodes and non-canonical fallbacks.
        for opcode in (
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
        ):
            assert parse_line(f"{opcode}\n").command == opcode
            assert _normalize_opcode(opcode) == opcode

        assert parse_line("t02\n").command == "T2"
        assert parse_line("M0106 S255\n").command == "M106"


class TestAnalyzeStreamFixtures:
    def test_klipper_fixture_statistics(self) -> None:
        cfg = HullGuardConfig()
        with (FIXTURES_DIR / "benchy_klipper.gcode").open(encoding="utf-8") as fh:
            stats, skip_reason = analyze_stream(fh, cfg)

        assert skip_reason is None
        assert len(stats) == 6

        # Layer 0: Bottom surface (20.0)
        l0 = stats[0]
        assert l0.index == 0
        assert l0.z_height == pytest.approx(0.2)
        assert l0.layer_height == pytest.approx(0.2)
        assert l0.solid_infill_e == pytest.approx(0.0)
        assert l0.total_solid_e == pytest.approx(20.0)

        # Layer 1: bottom shell Internal solid infill (24.0)
        l1 = stats[1]
        assert l1.solid_infill_e == pytest.approx(24.0)
        assert l1.total_solid_e == pytest.approx(24.0)

        # Layer 2: Sparse infill (4.0) ignores pure retraction, deretraction, prime, and wipe
        l2 = stats[2]
        assert l2.sparse_infill_e == pytest.approx(4.0)
        assert l2.solid_infill_e == pytest.approx(0.0)

        # Layer 3: Internal bridge (8.0) + Sparse infill (2.0); total_solid_e MUST exclude bridge
        l3 = stats[3]
        assert l3.bridge_e == pytest.approx(8.0)
        assert l3.sparse_infill_e == pytest.approx(2.0)
        assert l3.total_solid_e == pytest.approx(0.0)

        # Layer 4: Deck jump Internal solid infill (24.0) + Top surface (5.0) => total = 29.0
        l4 = stats[4]
        assert l4.solid_infill_e == pytest.approx(24.0)
        assert l4.total_solid_e == pytest.approx(29.0)
        assert l4.top_surface_e == pytest.approx(5.0)

        # Layer 5: Propagated Internal solid infill (20.0)
        l5 = stats[5]
        assert l5.solid_infill_e == pytest.approx(20.0)

    def test_bambu_fixture_statistics(self) -> None:
        cfg = HullGuardConfig()
        with (FIXTURES_DIR / "benchy_bambu.gcode").open(encoding="utf-8") as fh:
            stats, skip_reason = analyze_stream(fh, cfg)

        assert skip_reason is None
        assert len(stats) == 3

        # Layer 0: M82 Bottom surface E 1.2 -> 21.2 = 20.0
        assert stats[0].solid_infill_e == pytest.approx(0.0)
        assert stats[0].total_solid_e == pytest.approx(20.0)

        # Layer 1: Sparse infill (4.0), G92 E12.5 + G92 X0 Y0 + T1 Prime tower (4.0 ignored)
        assert stats[1].sparse_infill_e == pytest.approx(4.0)
        assert stats[1].solid_infill_e == pytest.approx(0.0)

        # Layer 2: M82 continues cleanly after G92 E12.5: Internal solid 24.0 + Top 4.0 = 28.0
        assert stats[2].solid_infill_e == pytest.approx(24.0)
        assert stats[2].total_solid_e == pytest.approx(28.0)
        assert stats[2].top_surface_e == pytest.approx(4.0)


class TestAnalyzeStreamEdgeCases:
    def test_header_m83_and_bom_handling(self) -> None:
        lines = [
            "\ufeff; start\n",
            "M83\n",
            "G1 F3600\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 E5.0\n",
            "G1 X20 Y10 E5.0\n",
        ]
        stats, reason = analyze_stream(lines, HullGuardConfig())
        assert reason is None
        assert len(stats) == 1
        assert stats[0].solid_infill_e == pytest.approx(10.0)

    def test_marlin_g91_without_explicit_m82_m83_and_g91_xyz_under_m82(self) -> None:
        # Without explicit M82/M83, G91 switches both XYZ and E to relative; G90 switches back
        marlin_lines = [
            "G91\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X5 Y0 E3.0 F3000\n",
            "G1 X5 Y0 E3.0\n",
            "G1 X0 Y0 E2.0\n",  # zero relative XY delta -> excluded!
            "G90\n",
            "G1 X20 Y0 E5.0\n",  # absolute E: see explicit M82 test below
        ]
        stats, _ = analyze_stream(marlin_lines, HullGuardConfig())
        assert stats[0].solid_infill_e == pytest.approx(6.0)

        # With explicit M82, G91 makes XYZ relative while E stays absolute
        m82_lines = [
            "M82\n",
            "G92 E0\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 E2.0 F3000\n",
            "G91\n",
            "G1 X5 Y0 E5.0\n",  # relative X=5 -> moves! absolute E delta = 3.0
            "G1 X0 Y0 E7.0\n",  # relative X=0,Y=0 -> stationary! delta=2.0 excluded, in_e=7.0
            "G90\n",
            "G1 X25 Y10 E10.0\n",  # cur_x was 15, now 25 -> moves! delta = 3.0
        ]
        stats2, _ = analyze_stream(m82_lines, HullGuardConfig())
        assert stats2[0].solid_infill_e == pytest.approx(8.0)

    def test_g92_without_e_does_not_reset_e_but_updates_xy(self) -> None:
        lines = [
            "M82\n",
            "G92 E0\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 E5.0 F3000\n",
            "G92 X0 Y0\n",  # resets XY to (0, 0), keeps in_e == 5.0
            "G1 X0 Y0 E7.0\n",  # stationary at (0, 0) -> excluded, in_e becomes 7.0
            "G1 X10 Y0 E11.0\n",  # moves to (10, 0), delta = 11.0 - 7.0 = 4.0
        ]
        stats, _ = analyze_stream(lines, HullGuardConfig())
        assert stats[0].solid_infill_e == pytest.approx(9.0)

    def test_full_circle_arc_qualifies_without_xy_delta(self) -> None:
        lines = [
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 F4800\n",
            "G2 X10 Y10 I5 J0 E3.0\n",  # full circle returning to same X,Y
        ]
        stats, _ = analyze_stream(lines, HullGuardConfig())
        assert stats[0].solid_infill_e == pytest.approx(3.0)

    def test_boundary_resets_clear_feature_type(self) -> None:
        lines = [
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 E4.0 F3000\n",
            "; CP TOOLCHANGE START\n",
            "G1 X50 Y50 E10.0\n",  # must not inherit Internal solid infill
            ";TYPE:Internal solid infill\n",
            "G1 X20 Y20 E2.0\n",
            "; EXECUTABLE_BLOCK_END\n",
            "G1 X0 Y0 E5.0\n",  # must not inherit Internal solid infill
        ]
        stats, _ = analyze_stream(lines, HullGuardConfig())
        assert stats[0].solid_infill_e == pytest.approx(6.0)

    def test_m200_volumetric_detection(self) -> None:
        skip_lines = ["M200 D1.75\n", ";LAYER_CHANGE\n", "G1 X10 Y10 E1.0\n"]
        stats, reason = analyze_stream(skip_lines, HullGuardConfig())
        assert stats == []
        assert reason is not None and "M200" in reason

        ok_lines = [
            "M200 D0\n",
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 E2.0\n",
        ]
        stats_ok, reason_ok = analyze_stream(ok_lines, HullGuardConfig())
        assert reason_ok is None
        assert stats_ok[0].solid_infill_e == pytest.approx(2.0)

    def test_no_layer_markers_returns_empty_stats(self) -> None:
        stats, reason = analyze_stream(["M83\n", "G1 X10 Y10 E1.0\n"], HullGuardConfig())
        assert reason is None
        assert stats == []

    def test_internal_bridge_capitalization_vs_exterior_bridge(self) -> None:
        lines = [
            "M83\n",
            "; CHANGE_LAYER\n",
            "; FEATURE: Internal Bridge\n",
            "G1 X10 Y10 F3000\n",
            "G1 X30 Y10 E12.0\n",
            "; FEATURE: Bridge\n",
            "G1 X40 Y10 E5.0\n",
        ]
        stats, reason = analyze_stream(lines, HullGuardConfig())
        assert reason is None
        assert stats[0].bridge_e == pytest.approx(17.0)
        assert stats[0].internal_bridge_e == pytest.approx(12.0)

    def test_wipe_brackets_exclude_wipe_moves_but_preserve_feature_after_wipe_end(
        self,
    ) -> None:
        lines = [
            "M83\n",
            "; CHANGE_LAYER\n",
            "; FEATURE: Internal solid infill\n",
            "G1 X50 Y10 E10.0 F4200\n",
            "; WIPE_START\n",
            "G1 X51 Y10 E0.2\n",  # inside wipe -> excluded from solid_infill_e
            "; WIPE_END\n",
            "G1 X60 Y10 E6.0\n",  # post-wipe solid infill without new ; FEATURE: -> counts!
        ]
        stats, _ = analyze_stream(lines, HullGuardConfig())
        assert stats[0].solid_infill_e == pytest.approx(16.0)


class TestAnalyzeStreamWithHeader:
    def test_sentinel_precedence_over_m200_and_early_abort(self) -> None:
        consumed = 0

        def _gen() -> object:
            nonlocal consumed
            for line in [
                "M200 D1.75\n",
                "; HULLGUARD_APPLIED v1.0.0 cfg=00000000\n",
                ";LAYER_CHANGE\n",
                "G1 X10 Y10 Eabc\n",  # must not be read when stop_on_sentinel=True
            ]:
                consumed += 1
                yield line

        result = analyze_stream_with_header(
            _gen(),  # type: ignore[arg-type]
            HullGuardConfig(),
            stop_on_sentinel=True,
        )
        assert result.has_sentinel is True
        assert result.skip_reason == "Already processed by HullGuard"
        assert result.stats == []
        assert consumed == 2

    def test_m200_without_sentinel_aborts_at_first_layer_change_or_eof(self) -> None:
        # With layer change
        res_layer = analyze_stream_with_header(
            [
                "M200 D1.75\n",
                ";LAYER_CHANGE\n",
                "G1 X10 Y10 Eabc\n",  # not reached because deferred M200 aborts at layer 0
            ],
            HullGuardConfig(),
            stop_on_sentinel=True,
        )
        assert res_layer.has_sentinel is False
        assert res_layer.skip_reason == "Volumetric extrusion (M200) is unsupported"
        assert res_layer.stats == []

        # Layerless M200
        res_eof = analyze_stream_with_header(
            ["M200 D1.75\n", "G1 X10 Y10 E1.0\n"],
            HullGuardConfig(),
            stop_on_sentinel=True,
        )
        assert res_eof.has_sentinel is False
        assert res_eof.skip_reason == "Volumetric extrusion (M200) is unsupported"

        # M200 after layer 0
        res_post = analyze_stream_with_header(
            [";LAYER_CHANGE\n", "M200 D1.75\n", "G1 X10 Y10 E1.0\n"],
            HullGuardConfig(),
            stop_on_sentinel=True,
        )
        assert res_post.skip_reason == "Volumetric extrusion (M200) is unsupported"

    def test_utf8_bom_sentinel_and_crlf_line_ending_detection(self) -> None:
        lines = [
            "\ufeff; HULLGUARD_APPLIED v1.0.0 cfg=deadbeef\r\n",
            "M83\r\n",
            ";LAYER_CHANGE\r\n",
            ";TYPE:Internal solid infill\r\n",
            "G1 X10 Y10 E4.0\r\n",
        ]
        res_full = analyze_stream_with_header(lines, HullGuardConfig(), stop_on_sentinel=False)
        assert res_full.has_sentinel is True
        assert res_full.skip_reason is None
        assert res_full.line_ending == "\r\n"
        assert len(res_full.stats) == 1
        assert res_full.stats[0].solid_infill_e == pytest.approx(4.0)

        res_default_nl = analyze_stream_with_header(["M83"], HullGuardConfig())
        assert res_default_nl.line_ending == "\n"

    def test_sentinel_inside_thumbnail_or_after_layer_change_is_ignored(self) -> None:
        lines = [
            "; THUMBNAIL_BLOCK_START\n",
            "; HULLGUARD_APPLIED v1.0.0 cfg=deadbeef\n",
            "; THUMBNAIL_BLOCK_END\n",
            "M83\n",
            ";LAYER_CHANGE\n",
            "; HULLGUARD_APPLIED v1.0.0 cfg=deadbeef\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 E5.0\n",
        ]
        res = analyze_stream_with_header(lines, HullGuardConfig(), stop_on_sentinel=True)
        assert res.has_sentinel is False
        assert res.skip_reason is None
        assert len(res.stats) == 1
        assert res.stats[0].solid_infill_e == pytest.approx(5.0)


class TestThumbnailHelpers:
    @pytest.mark.parametrize(
        "line",
        [
            "; THUMBNAIL_BLOCK_START\n",
            ";THUMBNAIL_BLOCK_START\r\n",
            "; thumbnail begin 16x16 64\n",
            ";thumbnail begin 96x96 128\n",
            "   ; THUMBNAIL_BLOCK_START\n",
            "\t; thumbnail begin 16x16 64\n",
            " \t ;   THUMBNAIL_BLOCK_START\n",
        ],
    )
    def test_is_thumbnail_start_line_matches_valid_markers(self, line: str) -> None:
        assert is_thumbnail_start_line(line) is True

    @pytest.mark.parametrize(
        "line",
        [
            "",
            "\n",
            "\r\n",
            "   \t\n",
            "G1 X10 Y10 E0.5\n",
            "  G1 X10 Y10 E0.5\n",
            "; LAYER_CHANGE\n",
            "  ; regular comment\n",
            "; thumbnail_block_start\n",
            "; THUMBNAIL BEGIN 16x16 64\n",
            "G1 X10 ; THUMBNAIL_BLOCK_START\n",
        ],
    )
    def test_is_thumbnail_start_line_rejects_non_markers(self, line: str) -> None:
        assert is_thumbnail_start_line(line) is False

    @pytest.mark.parametrize(
        "line",
        [
            "; THUMBNAIL_BLOCK_END\n",
            ";THUMBNAIL_BLOCK_END\r\n",
            "; thumbnail end\n",
            ";thumbnail end\n",
            "  ; THUMBNAIL_BLOCK_END\n",
            "\t; thumbnail end\n",
        ],
    )
    def test_is_thumbnail_end_line_matches_valid_markers(self, line: str) -> None:
        assert is_thumbnail_end_line(line) is True

    @pytest.mark.parametrize(
        "line",
        [
            "",
            "\n",
            "\r\n",
            "   \t\n",
            "G1 X10 Y10 E0.5\n",
            "  G1 X10 Y10 E0.5\n",
            "; LAYER_CHANGE\n",
            "  ; regular comment\n",
            "; thumbnail_block_end\n",
            "; THUMBNAIL END\n",
            "G1 X10 ; THUMBNAIL_BLOCK_END\n",
        ],
    )
    def test_is_thumbnail_end_line_rejects_non_markers(self, line: str) -> None:
        assert is_thumbnail_end_line(line) is False

    def test_indented_and_footer_thumbnail_blocks_skipped_across_pipeline(
        self, tmp_path: Path
    ) -> None:
        lines = [
            "; header start\n",
            "  ; THUMBNAIL_BLOCK_START\n",
            "; HULLGUARD_APPLIED v9.9.9 cfg=fake\n",
            ";LAYER_CHANGE\n",
            "  ; THUMBNAIL_BLOCK_END\n",
            "",
            "M83\n",
            ";LAYER_CHANGE\n",
            ";Z:0.2\n",
            ";HEIGHT:0.2\n",
            ";TYPE:Sparse infill\n",
            "G1 X10 Y10 F3000\n",
            "G1 X30 Y10 E4.0\n",
            ";LAYER_CHANGE\n",
            ";Z:0.4\n",
            ";HEIGHT:0.2\n",
            ";TYPE:Internal solid infill\n",
            "G1 X10 Y10 F3000\n",
            "G1 X50 Y10 E24.0\n",
            "\t; thumbnail begin 16x16 64\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X99 Y99 E100.0\n",
            "\t; thumbnail end\n",
            "; footer end\n",
        ]
        cfg = HullGuardConfig()

        stats, skip_reason = analyze_stream(lines, cfg)
        assert skip_reason is None
        assert len(stats) == 2
        assert stats[0].sparse_infill_e == pytest.approx(4.0)
        assert stats[1].solid_infill_e == pytest.approx(24.0)

        rewritten = list(
            rewrite_stream(
                lines,
                stats,
                {1: 0.90},
                cfg,
                version="0.0.0-test",
                line_ending="\n",
            )
        )
        # Footer thumbnail content must remain untouched verbatim
        assert "G1 X99 Y99 E100.0\n" in rewritten
        # Real layer 1 solid infill move must be scaled (24.0 * 0.90 = 21.6)
        assert "G1 X50 Y10 E21.60000\n" in rewritten

        src_file = tmp_path / "indented_thumbs.gcode"
        out_file = tmp_path / "indented_thumbs_out.gcode"
        src_file.write_text("".join(lines), encoding="utf-8")

        result = process_gcode_file(src_file, cfg, output_path=out_file)
        assert result.status is PipelineStatus.APPLIED
        assert result.layers_analyzed == 2
        assert result.layers_flagged == (1,)
        out_text = out_file.read_text(encoding="utf-8")
        assert "G1 X99 Y99 E100.0\n" in out_text
        assert "G1 X50 Y10 E21.60000\n" in out_text


class TestPass1StateIsolation:
    def test_pass1_g92_does_not_mutate_pass2_only_fields(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import hullguard.analyzer as analyzer_mod
        from hullguard.models import RewriteState
        from hullguard.state import GCodeStateMachine

        captured_states: list[RewriteState] = []

        def _make_machine(*, track_output_e: bool = True) -> GCodeStateMachine:
            st = RewriteState(out_e=123.45, needs_m82_resync=True)
            captured_states.append(st)
            return GCodeStateMachine(state=st, track_output_e=track_output_e)

        monkeypatch.setattr(analyzer_mod, "GCodeStateMachine", _make_machine)

        lines = [
            "M82\n",
            "G92 E10.0 X1.0 Y2.0\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X11.0 Y2.0 E15.0\n",
            "G92 E0\n",
        ]
        stats, reason = analyze_stream(lines, HullGuardConfig())
        assert reason is None
        assert stats[0].solid_infill_e == pytest.approx(5.0)
        assert len(captured_states) == 1
        assert captured_states[0].in_e == pytest.approx(0.0)
        assert captured_states[0].out_e == pytest.approx(123.45)
        assert captured_states[0].needs_m82_resync is True


def _force_slow_path_lines(lines: list[str]) -> list[str]:
    """Prefix canonical G0/G1/G2/G3 lines with a leading space so they bypass the fast path."""
    out: list[str] = []
    for idx, line in enumerate(lines):
        has_bom = idx == 0 and line.startswith("\ufeff")
        probe = line[1:] if has_bom else line
        if probe.startswith(("G0 ", "G0\t", "G1 ", "G1\t", "G2 ", "G2\t", "G3 ", "G3\t")):
            out.append(f"\ufeff {probe}" if has_bom else f" {line}")
        else:
            out.append(line)
    return out


class TestCanonicalG1FastPath:
    @pytest.mark.parametrize("fixture_name", ["benchy_klipper.gcode", "benchy_bambu.gcode"])
    def test_differential_fixtures_match_slow_path(self, fixture_name: str) -> None:
        cfg = HullGuardConfig()
        lines = (FIXTURES_DIR / fixture_name).read_text(encoding="utf-8").splitlines(keepends=True)
        fast_result = analyze_stream_with_header(lines, cfg)
        slow_result = analyze_stream_with_header(_force_slow_path_lines(lines), cfg)
        assert fast_result == slow_result

    def test_differential_modes_repeated_params_case_and_mixed_syntax(self) -> None:
        cfg = HullGuardConfig()
        lines = [
            "\ufeffG1 X1.0 Y2.0 E0.5\r\n",
            "G91\r\n",
            ";LAYER_CHANGE\r\n",
            ";Z:0.2\r\n",
            ";HEIGHT:0.2\r\n",
            ";TYPE:Internal solid infill\r\n",
            "G1 X5 Y0 E2.0 F3000\r\n",
            "G1\tx5\ty0\te1.5\r\n",
            "G1 X0 Y0 E1.0\r\n",
            "G1 \r\n",
            "G1\t\r\n",
            "G90\r\n",
            "M82\r\n",
            "G92 E10.0\r\n",
            "G1 X10 X20 Y5 y15 E11.0 e12.5 F4200\r\n",
            "G1 X20 Y15 E14.0\r\n",
            "G1 X25 Y15 E13.0\r\n",
            "G1 X30 Y15 F6000\r\n",
            "G92 X0 Y0\r\n",
            "G1 X0 Y0 E15.0\r\n",
            "G1 X10 Y0 E18.0 ; inline comment\r\n",
            "G1 X20 Y0 E20.0*42\r\n",
            "N100 G1 X30 Y0 E22.0\r\n",
            "g1 X40 Y0 E24.0\r\n",
            "G01 X50 Y0 E26.0\r\n",
            "  G1 X60 Y0 E28.0\r\n",
            ";WIPE_START\r\n",
            "G1 X62 Y0 E29.0\r\n",
            ";WIPE_END\r\n",
            "G1 X70 Y0 E31.0\r\n",
            ";TYPE:Outer wall\r\n",
            "G1 X80 Y0 E35.0\r\n",
            ";TYPE:Top surface\r\n",
            "G1 X90 Y0 E39.0\r\n",
            "; CP TOOLCHANGE START\r\n",
            "G1 X95 Y0 E42.0\r\n",
            ";LAYER_CHANGE\r\n",
            ";Z:0.4\r\n",
            ";HEIGHT:0.2\r\n",
            "M83\r\n",
            ";TYPE:Sparse infill\r\n",
            "G1 X10 Y10 E3.5\r\n",
            ";TYPE:Internal bridge\r\n",
            "G1 X20 Y10 E4.25\r\n",
            ";TYPE:Bridge\r\n",
            "G1 X30 Y10 E1.75\r\n",
            "; EXECUTABLE_BLOCK_END\r\n",
            "G1 X40 Y10 E5.0\r\n",
        ]

        fast_result = analyze_stream_with_header(lines, cfg)
        slow_result = analyze_stream_with_header(_force_slow_path_lines(lines), cfg)

        assert fast_result == slow_result
        assert fast_result.line_ending == "\r\n"
        assert len(fast_result.stats) == 2

    @pytest.mark.parametrize(
        "bad_g1",
        [
            "G1 X10 Eabc\n",
            "G1 X10 Enan\n",
            "G1 X10 Einf\n",
            "G1 X10 E-inf\n",
            "G1 X10 E\n",
            "G1 X10 Fbad\n",
            "G1 X10 Znan\n",
            "G1 X10 123\n",
            "G1\tX10\tEbad\n",
        ],
    )
    @pytest.mark.parametrize(
        "context_prefix",
        [
            ["M83\n"],  # before layer 0
            ["M83\n", ";LAYER_CHANGE\n", ";TYPE:Internal solid infill\n"],  # tracked feature
            ["M83\n", ";LAYER_CHANGE\n", ";TYPE:Outer wall\n"],  # untracked wall feature
            ["M83\n", ";LAYER_CHANGE\n", ";TYPE:Inner wall\n"],  # untracked wall feature
            [
                "M83\n",
                ";LAYER_CHANGE\n",
                ";TYPE:Internal solid infill\n",
                ";WIPE_START\n",
            ],  # inside wipe
        ],
    )
    def test_malformed_or_non_finite_canonical_g1_raises_value_error(
        self, context_prefix: list[str], bad_g1: str
    ) -> None:
        with pytest.raises(ValueError):
            analyze_stream_with_header([*context_prefix, bad_g1], HullGuardConfig())

    def test_canonical_g1_bypasses_parse_line_while_non_canonical_uses_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import hullguard.analyzer as analyzer_mod

        seen_in_parse_line: list[str] = []
        real_parse_line = analyzer_mod.parse_line

        def _spy_parse_line(line: str) -> ParsedLine:
            seen_in_parse_line.append(line)
            return real_parse_line(line)

        monkeypatch.setattr(analyzer_mod, "parse_line", _spy_parse_line)

        canonical_lines = [
            "G0 X5 Y5 F6000\n",
            "G0 X8 Y5\n",
            "G0\tX9\tY5\tF6000\n",
            "G0 ; rapid comment without params\n",
            "G0 X9.5 Y5 E0.5 ; rapid with E and inline comment\n",
            "G1 X10 Y10 E1.0\n",
            "G1\tX20\tY10\tE2.0\n",
            "G1 X30 Y10 F3000\n",
            "G1 \n",
            "G1 ; comment without params\n",
            "G2 ; arc comment without params\n",
            "G3\t; ccw arc comment without params\n",
            "G2 X10 Y10 I2 J0 E0.5\n",
            "G3 X20 Y20 I0 J5 E0.5 ; arc inline comment\n",
            "G2\tX25\tY20\tR5\tE0.5\n",
            "G1 X55 Y10 E0.5 ; inline\n",
            "G1 X56 Y10 E0.5 ; inline *42 ;TYPE:Outer wall\n",
        ]
        non_canonical_lines = [
            "g0 X5 Y5 F6000\n",
            "G00 X6 Y5 F6000\n",
            "  G0 X7 Y5 F6000\n",
            "N5 G0 X8 Y5 F6000\n",
            "G0 X9 Y5 F6000*42\n",
            "G0;no-space-comment\n",
            "g1 X35 Y10 E0.5\n",
            "g2 X36 Y10 I1 J0 E0.5\n",
            "G01 X40 Y10 E0.5\n",
            "G02 X41 Y10 I1 J0 E0.5\n",
            "G03 X42 Y10 I1 J0 E0.5\n",
            "  G1 X45 Y10 E0.5\n",
            "N10 G1 X50 Y10 E0.5\n",
            "G1 X60 Y10 E0.5*42\n",
            "G2 X65 Y10 I2 J0 E0.5*99 ; checksum in code\n",
            "G1;no-space-comment\n",
        ]
        stream = [
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            *canonical_lines,
            *non_canonical_lines,
        ]

        res = analyze_stream_with_header(stream, HullGuardConfig())
        assert res.skip_reason is None
        assert res.stats[0].solid_infill_e == pytest.approx(10.0)

        for line in canonical_lines:
            assert line not in seen_in_parse_line
        for line in non_canonical_lines:
            assert line in seen_in_parse_line

    def test_differential_unrolled_4tok_3tok_and_modal_transitions(self) -> None:
        cfg = HullGuardConfig()
        lines = [
            "M82\n",
            "G90\n",
            ";LAYER_CHANGE\n",
            ";Z:0.2\n",
            ";HEIGHT:0.2\n",
            ";TYPE:Outer wall\n",
            # Untracked 4-token moves with repeated and changing F tokens
            "G1 X10.0 Y10.0 E1.0 F3000\n",
            "G1 X20.0 Y10.0 E2.0 F3000\n",
            "G1 X20.0 Y20.0 E3.0 F4200\n",
            # Untracked 3-token move
            "G1 X25.0 Y20.0 E3.5\n",
            ";TYPE:Internal solid infill\n",
            # Tracked 4-token moves with repeated F, changing F, and zero-displacement move
            "G1 X35.0 Y20.0 E4.5 F4200\n",
            "G1 X45.0 Y20.0 E5.5 F4200\n",
            "G1 X45.0 Y20.0 E6.0 F4200\n",
            "G1 X55.0 Y25.0 E7.25 F3600\n",
            # Tracked 3-token moves
            "G1 X65.0 Y25.0 E8.25\n",
            "G1 X65.0 Y25.0 E8.5\n",
            # Slow-path G0 and G2 interleaved with fast-path moves
            "G0 X70.0 Y25.0 F6000\n",
            "G1 X80.0 Y25.0 E9.5 F3600\n",
            "G2 X85.0 Y30.0 I0.0 J5.0 E10.0\n",
            "G1 X90.0 Y30.0 E10.75 F3600\n",
            # Fallback canonical G1 with unchanged X and changed Y in absolute mode
            "G1 Y35.0 X90.0 E11.5 F3600\n",
            # G92 E/X/Y reset followed by fast-path moves
            "G92 E0.0\n",
            "G1 X95.0 Y35.0 E1.25 F3600\n",
            "G92 X0.0 Y0.0\n",
            "G1 X0.0 Y0.0 E2.0 F3600\n",
            "G1 X5.0 Y0.0 E2.75\n",
            # Wipe block with 4-token and 3-token moves (must still update cur_x/cur_y/in_e)
            ";WIPE_START\n",
            "G1 X7.0 Y0.0 E3.0 F3600\n",
            "G1 X8.0 Y0.0 E3.1\n",
            ";WIPE_END\n",
            "G1 X12.0 Y0.0 E4.1 F3600\n",
            # Switch to relative XYZ (G91) + relative E (M83) and back (G90 + M82)
            "G91\n",
            "M83\n",
            "G1 X5.0 Y0.0 E0.9 F3600\n",
            "G1 X0.0 Y0.0 E0.5 F3600\n",
            "G1 X0.0 Y4.0 E0.75\n",
            "G1 X2.0 Y0.0 E0.4 ; slow-path relative\n",
            "G90\n",
            "M82\n",
            "G92 E10.0\n",
            "G1 X20.0 Y4.0 E11.2 F3600\n",
            ";LAYER_CHANGE\n",
            ";Z:0.4\n",
            ";HEIGHT:0.2\n",
            "M83\n",
            ";TYPE:Sparse infill\n",
            "G1 X30.0 Y4.0 E1.5 F3600\n",
            "G1 X40.0 Y4.0 E1.25\n",
        ]

        fast_result = analyze_stream_with_header(lines, cfg)
        slow_result = analyze_stream_with_header(_force_slow_path_lines(lines), cfg)

        assert fast_result == slow_result
        assert len(fast_result.stats) == 2

    @pytest.mark.parametrize(
        "bad_g1",
        [
            # 4-token X Y E F malformed / non-finite tokens (after a cached valid F3000)
            "G1 X10 Y20 E1.0 Fbad\n",
            "G1 X10 Y20 E1.0 Fnan\n",
            "G1 X10 Y20 E1.0 Finf\n",
            "G1 X10 Y20 E1.0 F-inf\n",
            "G1 X10 Y20 E1.0 F\n",
            "G1 X10 Y20 Enan F3000\n",
            "G1 X10 Y20 Einf F3000\n",
            "G1 X10 Y20 Ebad F3000\n",
            "G1 Xnan Y20 E1.0 F3000\n",
            "G1 X10 Yinf E1.0 F3000\n",
            # 3-token X Y E malformed / non-finite tokens
            "G1 X10 Y20 Eabc\n",
            "G1 X10 Y20 Enan\n",
            "G1 X10 Y20 Einf\n",
            "G1 X10 Y20 E-inf\n",
            "G1 X10 Y20 E\n",
            "G1 Xnan Y20 E1.0\n",
            "G1 X10 Y-inf E1.0\n",
        ],
    )
    def test_unrolled_4tok_and_3tok_invalid_after_cached_f_raises_value_error(
        self, bad_g1: str
    ) -> None:
        prefix = [
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X1.0 Y1.0 E0.5 F3000\n",
            "G1 X2.0 Y1.0 E0.5 F3000\n",
        ]
        with pytest.raises(ValueError):
            analyze_stream_with_header([*prefix, bad_g1], HullGuardConfig())
        with pytest.raises(ValueError):
            analyze_stream_with_header(_force_slow_path_lines([*prefix, bad_g1]), HullGuardConfig())

    def test_hoisted_bom_and_line_ending_edge_cases(self) -> None:
        cfg = HullGuardConfig()

        # Empty stream defaults to LF with no stats
        empty = analyze_stream_with_header([], cfg)
        assert empty.stats == []
        assert empty.skip_reason is None
        assert empty.has_sentinel is False
        assert empty.line_ending == "\n"

        # First line lacks newline, second line establishes CRLF
        late_crlf = analyze_stream_with_header(
            [
                "\ufeff; header without newline",
                "M83\r\n",
                ";LAYER_CHANGE\r\n",
                ";TYPE:Internal solid infill\r\n",
                "G1 X10 Y0 E1.0 F3000\r\n",
            ],
            cfg,
        )
        assert late_crlf.line_ending == "\r\n"
        assert len(late_crlf.stats) == 1
        assert late_crlf.stats[0].solid_infill_e == pytest.approx(1.0)

        # Stream with no newlines at all defaults to LF
        no_newlines = analyze_stream_with_header(
            ["M83", ";LAYER_CHANGE", ";TYPE:Internal solid infill", "G1 X10 Y0 E1.5 F3000"],
            cfg,
        )
        assert no_newlines.line_ending == "\n"
        assert no_newlines.stats[0].solid_infill_e == pytest.approx(1.5)

    def test_differential_arcs_and_inline_comments(self) -> None:
        cfg = HullGuardConfig()
        lines = [
            "M83\n",
            "G90\n",
            ";LAYER_CHANGE\n",
            ";Z:0.2\n",
            ";HEIGHT:0.2\n",
            ";TYPE:Internal solid infill\n",
            # Establish position at (10, 20)
            "G1 X10 Y20 E1.0 F3000 ; start move\n",
            # Full-circle arcs without X/Y parameters (I, J, R, lowercase)
            "G2 I5 J0 E1.2\n",
            "G3 j-5 E0.8 ; ccw full circle\n",
            "G2\ti2.5\tj0\te0.5\n",
            # Full-circle arcs with X/Y equal to current position (zero XY displacement)
            "G2 X10 Y20 I5 J0 E1.5\n",
            "G3 X10 Y20 R5 E0.75 ; radius arc\n",
            "G3 X10 Y20 r2.5 E0.25\n",
            # G2/G3 without I/J/R: zero XY displacement must NOT accumulate; non-zero MUST
            "G2 X10 Y20 E0.9\n",
            "G3 X10 Y20 E0.9 F3000\n",
            "G2 X15 Y20 E1.1 F3000\n",
            "G3 X20 Y20 E0.6\n",
            # G1 with I/J/R and zero XY displacement must NOT be treated as an arc
            "G1 X20 Y20 I5 J0 E0.9\n",
            # G2/G3 without E (updates position only) and with negative E (retraction)
            "G2 X25 Y20 I2.5 J0\n",
            "G3 X30 Y20 I2.5 J0 E-0.5\n",
            # Inline comments with '*' and directive-like text (must be ignored)
            "G1 X35 Y20 E1.0 ; comment with *42 checksum-like text\n",
            "G1 X40 Y20 E1.0 ;TYPE:Outer wall\n",
            "G1 X45 Y20 E1.0 ;LAYER_CHANGE\n",
            "G1 X50 Y20 E1.0 ;WIPE_START\n",
            "G1 X55 Y20 E1.0 ; HULLGUARD_APPLIED\n",
            "G1 X60 Y20 E1.0 ;\n",
            "G1 X65 Y20 E1.0;no-space-before-semicolon\n",
            # Parameterless moves with inline comments
            "G1 ; no params\n",
            "G2 ; no params\n",
            "G3\t; no params\n",
            # Checksum in code slice before inline comment (falls back to parse_line)
            "G2 X70 Y20 I2.5 J0 E1.25*42 ; checksummed arc\n",
            # Relative XYZ full-circle arc with explicit X0 Y0
            "G91\n",
            "G2 X0 Y0 I3 J0 E0.4 ; relative full circle\n",
            "G3 X5 Y0 I2.5 J0 E0.6\n",
        ]

        fast_result = analyze_stream_with_header(lines, cfg)
        slow_result = analyze_stream_with_header(_force_slow_path_lines(lines), cfg)

        assert fast_result == slow_result
        assert fast_result.has_sentinel is False
        assert len(fast_result.stats) == 1
        # Expected sum: 1.0 + 1.2 + 0.8 + 0.5 + 1.5 + 0.75 + 0.25 + 1.1 + 0.6
        #               + 1.0*7 + 1.25 + 0.4 + 0.6 = 16.95
        assert fast_result.stats[0].solid_infill_e == pytest.approx(16.95)

    @pytest.mark.parametrize(
        "bad_line",
        [
            "G2 X10 Y20 Iabc J0 E1.0\n",
            "G2 X10 Y20 Inan J0 E1.0\n",
            "G3 X10 Y20 I0 Jinf E1.0\n",
            "G3 X10 Y20 R-inf E1.0\n",
            "G2 X10 Y20 I E1.0\n",
            "G3\tX10\tY20\trbad\tE1.0\n",
            "G1 X10 Y20 Ebad F3000 ; inline comment\n",
            "G2 X10 Y20 I1 J0 E1.0 123 ; inline comment\n",
        ],
    )
    def test_malformed_or_non_finite_arc_and_commented_lines_raise_value_error(
        self, bad_line: str
    ) -> None:
        prefix = [
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
        ]
        with pytest.raises(ValueError):
            analyze_stream_with_header([*prefix, bad_line], HullGuardConfig())
        with pytest.raises(ValueError):
            analyze_stream_with_header(
                _force_slow_path_lines([*prefix, bad_line]), HullGuardConfig()
            )

    def test_differential_g0_travels_e_tracking_relative_and_comments(self) -> None:
        cfg = HullGuardConfig()
        lines = [
            "M82\n",
            "G91\n",
            # Relative G0 before any absolute position is established (cur_x/cur_y None -> 0.0 + d)
            "G0 X2.5 Y3.5 F9000\n",
            "G0 X1.5 Y-0.5\n",
            "G90\n",
            ";LAYER_CHANGE\n",
            ";Z:0.2\n",
            ";HEIGHT:0.2\n",
            ";TYPE:Internal solid infill\n",
            # G0 X Y F with new and repeated F tokens, plus 3-token X Y Z and 2-token X Y
            "G0 X10.0 Y10.0 F9000\n",
            "G0 X15.0 Y10.0 F9000\n",
            "G0 X20.0 Y10.0 F12000\n",
            "G0 X22.0 Y10.0 Z0.4\n",
            "G0 X25.0 Y10.0\n",
            # Following G1 to same X/Y (25, 10) has zero XY displacement -> must NOT accumulate
            "G1 X25.0 Y10.0 E1.0 F3000\n",
            # G1 moving from (25, 10) to (35, 10) -> accumulates delta_e = 1.5
            "G1 X35.0 Y10.0 E2.5 F3000\n",
            # G0 with E in M82 mode must update in_e (2.5 -> 5.0) without accumulating LayerStats
            "G0 X45.0 Y10.0 E5.0 F9000\n",
            "G0 X50.0 Y10.0 E6.0\n",
            "G0 E7.0\n",
            # Next G1 in M82 sees in_e == 7.0, so delta_e = 9.0 - 7.0 = 2.0
            "G1 X60.0 Y10.0 E9.0 F3000\n",
            # G0 with inline comments (including checksum-like text and directive-like text)
            "G0 X70.0 Y10.0 F9000 ; rapid travel *42 ;TYPE:Outer wall\n",
            "G0 X75.0 Y10.0 ; 2-token with comment\n",
            # G0 with checksum in code slice (falls back to parse_line)
            "G0 X80.0 Y10.0 F9000*42\n",
            # Relative XYZ (G91) + relative E (M83) with G0 travels and G0 with E
            "G91\n",
            "M83\n",
            "G0 X5.0 Y0.0 F9000\n",
            "G0 X0.0 Y5.0\n",
            "G0 X5.0 Y0.0 E1.25 F9000\n",
            "G0 X5.0 Y0.0 E0.75\n",
            # Tracked relative G1 accumulates 1.0
            "G1 X5.0 Y0.0 E1.0 F3000\n",
            # Switch back to M82 to verify M83 G0 E updates carried into in_e
            # (9.0 + 1.25 + 0.75 + 1.0 = 12.0)
            "M82\n",
            "G1 X5.0 Y0.0 E13.5 F3000\n",
        ]

        fast_result = analyze_stream_with_header(lines, cfg)
        slow_result = analyze_stream_with_header(_force_slow_path_lines(lines), cfg)

        assert fast_result == slow_result
        assert len(fast_result.stats) == 1
        # Expected solid_infill_e: 1.5 + 2.0 + 1.0 + 1.5 = 6.0
        assert fast_result.stats[0].solid_infill_e == pytest.approx(6.0)

    @pytest.mark.parametrize(
        "bad_g0",
        [
            # 3-token X Y F malformed / non-finite tokens (after cached valid F9000)
            "G0 X10 Y20 Fbad\n",
            "G0 X10 Y20 Fnan\n",
            "G0 X10 Y20 Finf\n",
            "G0 X10 Y20 F-inf\n",
            "G0 X10 Y20 F\n",
            "G0 Xnan Y20 F9000\n",
            "G0 X10 Yinf F9000\n",
            "G0 Xbad Y20 F9000\n",
            # 2-token X Y malformed / non-finite tokens
            "G0 Xnan Y20\n",
            "G0 X10 Yinf\n",
            "G0 X10 Y-inf\n",
            "G0 Xbad Y20\n",
            "G0 X Y20\n",
            # Other malformed canonical G0 lines
            "G0 X10 123\n",
            "G0 X10 Y20 Ebad F9000\n",
            "G0\tX10\tY20\tFnan\n",
            "G0 X10 Y20 Fbad ; inline comment\n",
        ],
    )
    def test_malformed_or_non_finite_canonical_g0_raises_value_error(self, bad_g0: str) -> None:
        prefix = [
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G0 X1.0 Y1.0 F9000\n",
            "G0 X2.0 Y1.0 F9000\n",
        ]
        with pytest.raises(ValueError):
            analyze_stream_with_header([*prefix, bad_g0], HullGuardConfig())
        with pytest.raises(ValueError):
            analyze_stream_with_header(_force_slow_path_lines([*prefix, bad_g0]), HullGuardConfig())

    def test_differential_canonical_arc_unpack_layouts_and_modal_transitions(self) -> None:
        cfg = HullGuardConfig()
        lines = [
            "M82\n",
            "G90\n",
            ";LAYER_CHANGE\n",
            ";Z:0.2\n",
            ";HEIGHT:0.2\n",
            ";TYPE:Outer wall\n",
            # Untracked canonical arcs establishing position and F cache
            "G2 X10.0 Y10.0 I2.0 J0.0 E1.0 F3000\n",
            "G3 X15.0 Y10.0 I2.5 J0.0 E2.0 F3000\n",
            "G2 X20.0 Y10.0 R5.0 E3.0 F4200\n",
            "G3 X25.0 Y10.0 R5.0 E3.5\n",
            ";TYPE:Internal solid infill\n",
            # 6-token X Y I J E F: repeated F, changed F, and full-circle zero-XY-delta
            "G2 X30.0 Y10.0 I2.5 J0.0 E4.5 F4200\n",  # +1.0
            "G3 X35.0 Y10.0 I2.5 J0.0 E5.75 F3600\n",  # +1.25
            "G2 X35.0 Y10.0 I5.0 J0.0 E6.75 F3600\n",  # +1.0 (full circle, zero XY delta)
            # 5-token X Y I J E: normal and full-circle zero-XY-delta
            "G3 X40.0 Y10.0 I2.5 J0.0 E7.5\n",  # +0.75
            "G2 X40.0 Y10.0 I3.0 J0.0 E8.0\n",  # +0.5 (full circle, zero XY delta)
            # 5-token X Y R E F: repeated F, changed F, and full-circle zero-XY-delta
            "G2 X45.0 Y10.0 R5.0 E9.0 F3600\n",  # +1.0
            "G3 X50.0 Y10.0 R5.0 E10.5 F4800\n",  # +1.5
            "G2 X50.0 Y10.0 R4.0 E11.0 F4800\n",  # +0.5 (full circle, zero XY delta)
            # 4-token X Y R E: normal and full-circle zero-XY-delta
            "G3 X55.0 Y10.0 R5.0 E11.75\n",  # +0.75
            "G2 X55.0 Y10.0 R2.5 E12.25\n",  # +0.5 (full circle, zero XY delta)
            # G2/G3 without I/J/R must keep has_arc_param=False (zero-XY does not accumulate)
            "G2 X55.0 Y10.0 E13.0 F4800\n",  # +0.0 (stationary, not an arc)
            "G3 X55.0 Y10.0 E13.5\n",  # +0.0 (stationary, not an arc)
            # G1 with I/J/R must keep is_arc=False (zero-XY does not accumulate)
            "G1 X55.0 Y10.0 I5.0 J0.0 E14.0 F4800\n",  # +0.0
            "G1 X55.0 Y10.0 R5.0 E14.5\n",  # +0.0
            # Non-canonical parameter orders / fallback loop reusing & updating last_f_tok
            "G2 X60.0 Y10.0 J0.0 I2.5 E15.5 F4800\n",  # +1.0 (fallback reuses F4800)
            "G3 X65.0 Y10.0 E16.5 I2.5 J0.0 F5400\n",  # +1.0 (fallback updates cache to F5400)
            "G2 X70.0 Y10.0 I2.5 J0.0 E17.5 F5400\n",  # +1.0 (fast path hits cached F5400)
            "G2 X75.0 Y10.0 I2.5 J0.0 K0.0 E18.25 f5400\n",  # +0.75 (lowercase f uncached)
            "G2 X77.5 Y10.0 J0.0 I1.25 E18.5\n",  # +0.25 (5-tok non-canonical order fallback)
            "G3\tX80.0\tY10.0\tI2.5\tJ0.0\tE19.0\tF5400 ; tab + inline comment\n",  # +0.5
            # G92 resets followed by canonical arcs
            "G92 E0.0\n",
            "G2 X85.0 Y10.0 I2.5 J0.0 E1.25 F5400\n",  # +1.25
            "G92 X0.0 Y0.0\n",
            "G3 X0.0 Y0.0 R3.0 E2.0 F5400\n",  # +0.75 (full circle at reset origin)
            # Wipe block with canonical arcs (updates state without accumulating)
            ";WIPE_START\n",
            "G2 X2.0 Y0.0 I1.0 J0.0 E2.5 F5400\n",
            "G3 X4.0 Y0.0 R2.0 E3.0\n",
            ";WIPE_END\n",
            "G2 X8.0 Y0.0 I2.0 J0.0 E4.0 F5400\n",  # +1.0
            # Retraction / zero-E arc (updates in_e without accumulating)
            "G3 X10.0 Y0.0 I1.0 J0.0 E3.5 F5400\n",
            # Switch to relative XYZ (G91) + relative E (M83)
            "G91\n",
            "M83\n",
            "G2 X0.0 Y0.0 I3.0 J0.0 E0.5 F5400\n",  # +0.5 (relative full circle, 6-tok)
            "G3 X0.0 Y0.0 I3.0 J0.0 E0.25\n",  # +0.25 (relative full circle, 5-tok IJ)
            "G2 X0.0 Y0.0 R3.0 E0.5 F3600\n",  # +0.5 (relative full circle, 5-tok R F)
            "G3 X0.0 Y0.0 R3.0 E0.25\n",  # +0.25 (relative full circle, 4-tok R)
            "G2 X5.0 Y0.0 I2.5 J0.0 E0.75 F3600\n",  # +0.75
            # Switch back to G90 + M82
            "G90\n",
            "M82\n",
            "G92 E10.0\n",
            "G3 X20.0 Y0.0 R5.0 E11.5 F3600\n",  # +1.5
            ";LAYER_CHANGE\n",
            ";Z:0.4\n",
            ";HEIGHT:0.2\n",
            "M83\n",
            ";TYPE:Sparse infill\n",
            "G2 X30.0 Y0.0 I5.0 J0.0 E1.25 F3600\n",  # +1.25
            "G3 X40.0 Y0.0 R5.0 E0.75\n",  # +0.75
        ]

        fast_result = analyze_stream_with_header(lines, cfg)
        slow_result = analyze_stream_with_header(_force_slow_path_lines(lines), cfg)

        assert fast_result == slow_result
        assert len(fast_result.stats) == 2
        assert fast_result.stats[0].solid_infill_e == pytest.approx(20.0)
        assert fast_result.stats[1].sparse_infill_e == pytest.approx(2.0)

    @pytest.mark.parametrize(
        "bad_arc",
        [
            # 6-token X Y I J E F malformed / non-finite tokens (after cached valid F3000)
            "G2 X10 Y20 I1 J0 E1.0 Fbad\n",
            "G2 X10 Y20 I1 J0 E1.0 Fnan\n",
            "G2 X10 Y20 I1 J0 E1.0 Finf\n",
            "G2 X10 Y20 I1 J0 E1.0 F-inf\n",
            "G2 X10 Y20 I1 J0 E1.0 F\n",
            "G2 X10 Y20 I1 J0 Enan F3000\n",
            "G2 X10 Y20 I1 J0 Einf F3000\n",
            "G2 X10 Y20 I1 J0 Ebad F3000\n",
            "G2 X10 Y20 I1 J0 E F3000\n",
            "G2 X10 Y20 Inan J0 E1.0 F3000\n",
            "G2 X10 Y20 Iinf J0 E1.0 F3000\n",
            "G2 X10 Y20 Ibad J0 E1.0 F3000\n",
            "G2 X10 Y20 I J0 E1.0 F3000\n",
            "G3 X10 Y20 I1 Jnan E1.0 F3000\n",
            "G3 X10 Y20 I1 J-inf E1.0 F3000\n",
            "G3 X10 Y20 I1 Jbad E1.0 F3000\n",
            "G3 X10 Y20 I1 J E1.0 F3000\n",
            "G3 Xnan Y20 I1 J0 E1.0 F3000\n",
            "G3 X10 Yinf I1 J0 E1.0 F3000\n",
            "G3 Xbad Y20 I1 J0 E1.0 F3000\n",
            # 5-token X Y I J E malformed / non-finite tokens
            "G2 X10 Y20 I1 J0 Ebad\n",
            "G2 X10 Y20 I1 J0 Enan\n",
            "G2 X10 Y20 I1 J0 Einf\n",
            "G2 X10 Y20 I1 J0 E-inf\n",
            "G2 X10 Y20 I1 J0 E\n",
            "G2 X10 Y20 Inan J0 E1.0\n",
            "G2 X10 Y20 I1 Jinf E1.0\n",
            "G2 X10 Y20 Ibad J0 E1.0\n",
            "G2 X10 Y20 I1 J E1.0\n",
            "G3 Xnan Y20 I1 J0 E1.0\n",
            "G3 X10 Y-inf I1 J0 E1.0\n",
            # 5-token X Y R E F malformed / non-finite tokens (after cached valid F3000)
            "G2 X10 Y20 R5 E1.0 Fbad\n",
            "G2 X10 Y20 R5 E1.0 Fnan\n",
            "G2 X10 Y20 R5 E1.0 Finf\n",
            "G2 X10 Y20 R5 E1.0 F-inf\n",
            "G2 X10 Y20 R5 E1.0 F\n",
            "G2 X10 Y20 Rnan E1.0 F3000\n",
            "G2 X10 Y20 Rinf E1.0 F3000\n",
            "G2 X10 Y20 R-inf E1.0 F3000\n",
            "G2 X10 Y20 Rbad E1.0 F3000\n",
            "G2 X10 Y20 R E1.0 F3000\n",
            "G3 X10 Y20 R5 Enan F3000\n",
            "G3 X10 Y20 R5 Ebad F3000\n",
            "G3 Xnan Y20 R5 E1.0 F3000\n",
            "G3 X10 Yinf R5 E1.0 F3000\n",
            # 4-token X Y R E malformed / non-finite tokens
            "G2 X10 Y20 Rnan E1.0\n",
            "G2 X10 Y20 Rinf E1.0\n",
            "G2 X10 Y20 R-inf E1.0\n",
            "G2 X10 Y20 Rbad E1.0\n",
            "G2 X10 Y20 R E1.0\n",
            "G3 X10 Y20 R5 Enan\n",
            "G3 X10 Y20 R5 Einf\n",
            "G3 X10 Y20 R5 Ebad\n",
            "G3 X10 Y20 R5 E\n",
            "G3 Xnan Y20 R5 E1.0\n",
            "G3 X10 Y-inf R5 E1.0\n",
            # Fallback-loop malformed F after cached valid F3000
            "G2 X10 Y20 J0 I1 E1.0 Fbad\n",
            "G2 X10 Y20 J0 I1 E1.0 Fnan\n",
            "G2 X10 Y20 J0 I1 E1.0 F\n",
        ],
    )
    def test_canonical_arc_layouts_invalid_after_cached_f_raises_value_error(
        self, bad_arc: str
    ) -> None:
        prefix = [
            "M83\n",
            ";LAYER_CHANGE\n",
            ";TYPE:Internal solid infill\n",
            "G1 X1.0 Y1.0 E0.5 F3000\n",
            "G2 X2.0 Y1.0 I0.5 J0.0 E0.5 F3000\n",
        ]
        with pytest.raises(ValueError):
            analyze_stream_with_header([*prefix, bad_arc], HullGuardConfig())
        with pytest.raises(ValueError):
            analyze_stream_with_header(
                _force_slow_path_lines([*prefix, bad_arc]), HullGuardConfig()
            )
