"""Unit tests for HullGuard Slice 3: Z-segmenter, transition detector, and Z-speed solver."""

from __future__ import annotations

from pathlib import Path

import pytest

from hullguard import (
    HullGuardConfig,
    LayerStats,
    analyze_stream,
    compute_layer_flow_multipliers,
    compute_smoothed_outer_feeds,
    detect_transition_layers,
    partition_z_segments,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _layer(
    index: int,
    *,
    z_height: float | None = None,
    layer_height: float | None = 0.2,
    solid_infill_e: float = 0.0,
    total_solid_e: float | None = None,
    sparse_infill_e: float = 0.0,
    bridge_e: float = 0.0,
    outer_wall_nominal_f: float | None = 6000.0,
    internal_bridge_e: float = 0.0,
    top_surface_e: float = 0.0,
) -> LayerStats:
    return LayerStats(
        index=index,
        z_height=z_height if z_height is not None else round((index + 1) * 0.2, 4),
        layer_height=layer_height,
        solid_infill_e=solid_infill_e,
        total_solid_e=solid_infill_e if total_solid_e is None else total_solid_e,
        sparse_infill_e=sparse_infill_e,
        bridge_e=bridge_e,
        outer_wall_nominal_f=outer_wall_nominal_f,
        internal_bridge_e=internal_bridge_e,
        top_surface_e=top_surface_e,
    )


class TestPartitionZSegments:
    def test_empty_returns_empty(self) -> None:
        assert partition_z_segments([]) == []

    def test_monotonic_and_equal_z_stay_single_segment(self) -> None:
        stats = [
            _layer(0, z_height=0.2),
            _layer(1, z_height=0.4),
            _layer(2, z_height=0.4),  # equal Z does not split
            _layer(3, z_height=0.6),
        ]
        segs = partition_z_segments(stats)
        assert len(segs) == 1
        assert [s.index for s in segs[0]] == [0, 1, 2, 3]

    def test_by_object_z_reset_splits_preserving_global_indices(self) -> None:
        stats = [
            _layer(0, z_height=0.2),
            _layer(1, z_height=0.4),
            _layer(2, z_height=0.6),
            _layer(3, z_height=0.2),
            _layer(4, z_height=0.4),
        ]
        segs = partition_z_segments(stats)
        assert len(segs) == 2
        assert [s.index for s in segs[0]] == [0, 1, 2]
        assert [s.index for s in segs[1]] == [3, 4]

    def test_interleaved_none_z_height_does_not_break_or_mask_reset(self) -> None:
        stats = [
            _layer(0, z_height=0.2),
            LayerStats(0, None, 0.2, 0.0, 0.0, 0.0, 0.0, None),
            _layer(2, z_height=0.6),
            LayerStats(3, None, 0.2, 0.0, 0.0, 0.0, 0.0, None),
            _layer(4, z_height=0.2),  # drops below prev_z=0.6 -> new segment
        ]
        segs = partition_z_segments(stats)
        assert len(segs) == 2
        assert [len(segs[0]), len(segs[1])] == [4, 1]


class TestDetectTransitionLayers:
    def test_bottom_shell_never_flagged(self) -> None:
        cfg = HullGuardConfig()
        stats = [
            _layer(0, solid_infill_e=0.0, total_solid_e=25.0, sparse_infill_e=0.0),
            _layer(1, solid_infill_e=30.0, total_solid_e=30.0, sparse_infill_e=0.0),
            _layer(2, solid_infill_e=30.0, total_solid_e=30.0, sparse_infill_e=0.0),
        ]
        assert detect_transition_layers(stats, cfg) == set()

    def test_sparse_to_solid_and_bridge_lookback(self) -> None:
        cfg = HullGuardConfig(propagate_layers=1)
        # Direct sparse -> solid
        stats_direct = [
            _layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            _layer(2, solid_infill_e=25.0, total_solid_e=25.0),
            _layer(3, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_direct, cfg) == {2, 3}

        # Sparse -> exterior Bridge (internal_bridge_e=0) -> solid: only solid layer flagged
        stats_bridge = [
            _layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            _layer(2, bridge_e=10.0, sparse_infill_e=0.0, total_solid_e=0.0, internal_bridge_e=0.0),
            _layer(3, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_bridge, cfg) == {3}

        # Sparse -> Internal Bridge -> solid: Internal Bridge layer is also flagged when enabled
        stats_internal_bridge = [
            _layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            _layer(2, bridge_e=10.0, internal_bridge_e=10.0, sparse_infill_e=0.0, total_solid_e=0.0),
            _layer(3, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_internal_bridge, cfg) == {2, 3}
        assert detect_transition_layers(
            stats_internal_bridge, HullGuardConfig(propagate_layers=1, attenuate_transition_bridges=False)
        ) == {3}

    def test_infill_combination_zero_sparse_odd_layer_lookback(self) -> None:
        cfg = HullGuardConfig(propagate_layers=1)
        stats = [
            _layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=8.0, total_solid_e=0.0),
            _layer(2, sparse_infill_e=0.0, total_solid_e=1.5),  # infill_combination odd layer
            _layer(3, solid_infill_e=25.0, total_solid_e=25.0),
            _layer(4, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats, cfg) == {3, 4}

    def test_sloped_deck_bridge_with_colocated_sparse_infill(self) -> None:
        # Bridge layer also has >= 0.5 mm sparse infill; total_solid_e excludes bridge_e so it stays 0.0
        cfg = HullGuardConfig()
        stats = [
            _layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            _layer(2, bridge_e=12.0, sparse_infill_e=2.0, total_solid_e=0.0),
            _layer(3, solid_infill_e=24.0, total_solid_e=29.0),
        ]
        assert detect_transition_layers(stats, cfg) == {3}

    def test_non_cascading_and_bounded_propagation(self) -> None:
        stats = [
            _layer(0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=4.0, total_solid_e=0.0),
            _layer(2, solid_infill_e=25.0, total_solid_e=25.0),
            _layer(3, solid_infill_e=25.0, total_solid_e=25.0),
            _layer(4, solid_infill_e=25.0, total_solid_e=25.0),
            _layer(5, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats, HullGuardConfig(propagate_layers=1)) == {2, 3}
        assert detect_transition_layers(stats, HullGuardConfig(propagate_layers=0)) == {2}

        # Stops early when next layer solid_infill_e drops below min_solid_e_mm
        stats_short = [
            _layer(0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=4.0, total_solid_e=0.0),
            _layer(2, solid_infill_e=25.0, total_solid_e=25.0),
            _layer(3, solid_infill_e=5.0, total_solid_e=5.0),
            _layer(4, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_short, HullGuardConfig(propagate_layers=3)) == {2}

    def test_by_object_returns_global_indices_and_isolates_segments(self) -> None:
        cfg = HullGuardConfig(propagate_layers=1)
        stats: list[LayerStats] = []
        # Object 1: layers 0..49, ends with sparse infill at index 49
        for i in range(49):
            stats.append(_layer(i, z_height=round((i + 1) * 0.2, 4), total_solid_e=0.0, sparse_infill_e=0.0))
        stats.append(_layer(49, z_height=10.0, sparse_infill_e=6.0, total_solid_e=0.0))
        # Object 2: starts at global index 50 (z resets to 0.2) with solid layer 50 (must NOT flag!),
        # then sparse at 51, solid transition at 52 & 53
        stats.append(_layer(50, z_height=0.2, solid_infill_e=30.0, total_solid_e=30.0))
        stats.append(_layer(51, z_height=0.4, sparse_infill_e=5.0, total_solid_e=0.0))
        stats.append(_layer(52, z_height=0.6, solid_infill_e=25.0, total_solid_e=25.0))
        stats.append(_layer(53, z_height=0.8, solid_infill_e=25.0, total_solid_e=25.0))

        assert detect_transition_layers(stats, cfg) == {52, 53}

    def test_fixture_integration_klipper_and_bambu(self) -> None:
        cfg = HullGuardConfig()
        with (FIXTURES_DIR / "benchy_klipper.gcode").open(encoding="utf-8") as fh:
            k_stats, _ = analyze_stream(fh, cfg)
        # Default preserve_top_backing_layer=True protects Layer 3 under Layer 4 Top surface
        assert detect_transition_layers(k_stats, cfg) == {4, 5}
        assert detect_transition_layers(
            k_stats, HullGuardConfig(preserve_top_backing_layer=False)
        ) == {3, 4, 5}
        assert detect_transition_layers(
            k_stats,
            HullGuardConfig(
                preserve_top_backing_layer=False, attenuate_transition_bridges=False
            ),
        ) == {4, 5}

        with (FIXTURES_DIR / "benchy_bambu.gcode").open(encoding="utf-8") as fh:
            b_stats, _ = analyze_stream(fh, cfg)
        assert detect_transition_layers(b_stats, cfg) == {2}

    def test_top_backing_protection_and_graduated_flow_decay(self) -> None:
        stats = [
            _layer(0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            _layer(2, bridge_e=50.0, internal_bridge_e=50.0, total_solid_e=0.0),
            # Layer 3 has tiny 0.3 mm Top surface sliver -> must NOT protect Layer 2!
            _layer(3, solid_infill_e=50.0, total_solid_e=50.3, top_surface_e=0.3),
            _layer(4, solid_infill_e=50.0, total_solid_e=50.0),
            _layer(5, solid_infill_e=50.0, total_solid_e=50.0),
            _layer(6, solid_infill_e=1.0, total_solid_e=40.0, top_surface_e=39.0),
        ]

        # Both toggles ON: L2=0.85, L3=0.85, L4=0.90, L5 protected under L6 Top surface
        mults_both = compute_layer_flow_multipliers(
            stats,
            HullGuardConfig(
                solid_flow_mult=0.85,
                propagate_layers=2,
                preserve_top_backing_layer=True,
                enable_graduated_flow_decay=True,
            ),
        )
        assert mults_both == pytest.approx({2: 0.85, 3: 0.85, 4: 0.90})

        # Backing protection OFF, graduated decay ON: L5 included at 0.95
        mults_decay_only = compute_layer_flow_multipliers(
            stats,
            HullGuardConfig(
                solid_flow_mult=0.85,
                propagate_layers=2,
                preserve_top_backing_layer=False,
                enable_graduated_flow_decay=True,
            ),
        )
        assert mults_decay_only == pytest.approx({2: 0.85, 3: 0.85, 4: 0.90, 5: 0.95})

        # Both toggles OFF: flat 0.85 on L2..L5
        mults_flat = compute_layer_flow_multipliers(
            stats,
            HullGuardConfig(
                solid_flow_mult=0.85,
                propagate_layers=2,
                preserve_top_backing_layer=False,
                enable_graduated_flow_decay=False,
            ),
        )
        assert mults_flat == pytest.approx({2: 0.85, 3: 0.85, 4: 0.85, 5: 0.85})


class TestComputeSmoothedOuterFeeds:
    def test_disabled_by_default_returns_all_none(self) -> None:
        stats = [_layer(0, outer_wall_nominal_f=1800.0), _layer(1, outer_wall_nominal_f=6000.0)]
        assert compute_smoothed_outer_feeds(stats, HullGuardConfig()) == [None, None]

    def test_uniform_layers_never_self_cap(self) -> None:
        cfg = HullGuardConfig(enable_speed_smoothing=True)
        stats = [_layer(i, outer_wall_nominal_f=6000.0) for i in range(5)]
        assert compute_smoothed_outer_feeds(stats, cfg) == [None] * 5

    def test_layer_0_anchor_exclusion_and_opt_in_anchor_0(self) -> None:
        stats = [
            _layer(0, outer_wall_nominal_f=1800.0),
            _layer(1, outer_wall_nominal_f=6000.0),
            _layer(2, outer_wall_nominal_f=6000.0),
        ]
        # Default min_speed_anchor_layer=1 ignores Layer 0 bed adhesion
        cfg_default = HullGuardConfig(enable_speed_smoothing=True, min_speed_anchor_layer=1)
        assert compute_smoothed_outer_feeds(stats, cfg_default) == [None, None, None]

        # min_speed_anchor_layer=0 ramps up from Layer 0 (step = 20*60 = 1200)
        cfg_l0 = HullGuardConfig(enable_speed_smoothing=True, min_speed_anchor_layer=0)
        assert compute_smoothed_outer_feeds(stats, cfg_l0) == [None, 3000.0, 4200.0]

    def test_short_segment_returns_none_without_index_error(self) -> None:
        cfg = HullGuardConfig(enable_speed_smoothing=True, min_speed_anchor_layer=2)
        stats = [_layer(0, outer_wall_nominal_f=1800.0), _layer(1, outer_wall_nominal_f=6000.0)]
        assert compute_smoothed_outer_feeds(stats, cfg) == [None, None]

    def test_pre_pass_floor_clamping(self) -> None:
        # Floor is 10 mm/s = 600 mm/min, step is 20 mm/s = 1200 mm/min
        cfg = HullGuardConfig(
            enable_speed_smoothing=True,
            max_z_speed_step_mm_s=20.0,
            min_outer_wall_speed_mm_s=10.0,
            min_speed_anchor_layer=1,
        )
        stats = [
            _layer(0, outer_wall_nominal_f=1800.0),
            _layer(1, outer_wall_nominal_f=6000.0),
            _layer(2, outer_wall_nominal_f=300.0),  # below floor 600 -> clamped to 600 pre-pass!
            _layer(3, outer_wall_nominal_f=6000.0),
        ]
        caps = compute_smoothed_outer_feeds(stats, cfg)
        # Neighbor layers 1 & 3 must get 600 + 1200 = 1800.0 (NOT 300 + 1200 = 1500.0)
        # Layer 2 itself gets 600.0 (Wait: 600 >= 300 - 1, so no-self-cap returns None on layer 2 because 600 is not < 300!)
        assert caps == [None, 1800.0, None, 1800.0]

    def test_none_gaps_leading_interior_and_trailing(self) -> None:
        cfg = HullGuardConfig(
            enable_speed_smoothing=True,
            max_z_speed_step_mm_s=20.0,  # 1200 mm/min per 0.2 mm layer
            min_speed_anchor_layer=1,
        )
        stats = [
            _layer(0, outer_wall_nominal_f=1800.0),
            _layer(1, outer_wall_nominal_f=None),    # leading None at anchor layer
            _layer(2, outer_wall_nominal_f=6000.0),
            _layer(3, outer_wall_nominal_f=None),    # interior None gap
            _layer(4, outer_wall_nominal_f=2400.0),  # overhang dip
            _layer(5, outer_wall_nominal_f=6000.0),
            _layer(6, outer_wall_nominal_f=None),    # trailing None
        ]
        caps = compute_smoothed_outer_feeds(stats, cfg)
        # Layer 2 sees backward gap across layer 3 (2 steps * 1200 = 2400) from 2400 -> 4800.0
        # Layer 5 sees forward 1 step from 2400 -> 3600.0
        assert caps == [None, None, 4800.0, None, None, 3600.0, None]

    def test_symmetric_variable_layer_height_steps(self) -> None:
        # ref_step_f = 20 * 60 = 1200 per 0.2 mm
        # 0.1 mm -> 600 mm/min, 0.4 mm -> 2400 mm/min, None/<=0 -> 0.2 mm -> 1200 mm/min
        cfg = HullGuardConfig(
            enable_speed_smoothing=True,
            max_z_speed_step_mm_s=20.0,
            min_speed_anchor_layer=1,
        )
        stats = [
            _layer(0, layer_height=0.2, outer_wall_nominal_f=1800.0),
            _layer(1, layer_height=0.2, outer_wall_nominal_f=6000.0),
            _layer(2, layer_height=0.1, outer_wall_nominal_f=6000.0),  # step between 1 & 2 is lh(2)=0.1 -> 600
            _layer(3, layer_height=0.1, outer_wall_nominal_f=2400.0),  # dip at 3; step between 2 & 3 is lh(3)=0.1 -> 600
            _layer(4, layer_height=0.4, outer_wall_nominal_f=6000.0),  # step between 3 & 4 is lh(4)=0.4 -> 2400
            _layer(5, layer_height=-0.1, outer_wall_nominal_f=6000.0), # invalid <= 0 falls back to 0.2 -> 1200 (capped at 4800+1200=6000 -> None)
        ]
        caps = compute_smoothed_outer_feeds(stats, cfg)
        # Backward: L2 = 2400 + 600 = 3000; L1 = 3000 + 600 = 3600
        # Forward: L4 = 2400 + 2400 = 4800; L5 = 4800 + 1200 = 6000 (not < 6000 - 1 -> None)
        assert caps == [None, 3600.0, 3000.0, None, 4800.0, None]

    def test_by_object_z_segments_isolate_speed_caps(self) -> None:
        cfg = HullGuardConfig(enable_speed_smoothing=True, min_speed_anchor_layer=1)
        stats = [
            # Object 1
            _layer(0, z_height=0.2, outer_wall_nominal_f=1800.0),
            _layer(1, z_height=0.4, outer_wall_nominal_f=6000.0),
            _layer(2, z_height=0.6, outer_wall_nominal_f=1800.0),
            # Object 2 (Z resets)
            _layer(3, z_height=0.2, outer_wall_nominal_f=1800.0),
            _layer(4, z_height=0.4, outer_wall_nominal_f=6000.0),
            _layer(5, z_height=0.6, outer_wall_nominal_f=6000.0),
        ]
        caps = compute_smoothed_outer_feeds(stats, cfg)
        assert caps == [None, 3000.0, None, None, None, None]

    def test_fixture_integration_klipper_speed_smoothing(self) -> None:
        cfg = HullGuardConfig(enable_speed_smoothing=True)
        with (FIXTURES_DIR / "benchy_klipper.gcode").open(encoding="utf-8") as fh:
            k_stats, _ = analyze_stream(fh, cfg)
        assert compute_smoothed_outer_feeds(k_stats, cfg) == [
            None,
            None,
            4800.0,
            3600.0,
            None,
            3600.0,
        ]
