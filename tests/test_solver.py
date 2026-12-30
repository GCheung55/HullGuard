"""Unit tests for HullGuard Slice 3: Z-segmenter and transition solver."""

from __future__ import annotations

import pytest

from hullguard import (
    HullGuardConfig,
    LayerStats,
    analyze_stream,
    compute_layer_flow_multipliers,
    detect_transition_layers,
    partition_z_segments,
)
from tests._helpers import FIXTURES_DIR, make_layer


class TestPartitionZSegments:
    def test_empty_returns_empty(self) -> None:
        assert partition_z_segments([]) == []

    def test_monotonic_and_equal_z_stay_single_segment(self) -> None:
        stats = [
            make_layer(0, z_height=0.2),
            make_layer(1, z_height=0.4),
            make_layer(2, z_height=0.4),  # equal Z does not split
            make_layer(3, z_height=0.6),
        ]
        segs = partition_z_segments(stats)
        assert len(segs) == 1
        assert [s.index for s in segs[0]] == [0, 1, 2, 3]

    def test_by_object_z_reset_splits_preserving_global_indices(self) -> None:
        stats = [
            make_layer(0, z_height=0.2),
            make_layer(1, z_height=0.4),
            make_layer(2, z_height=0.6),
            make_layer(3, z_height=0.2),
            make_layer(4, z_height=0.4),
        ]
        segs = partition_z_segments(stats)
        assert len(segs) == 2
        assert [s.index for s in segs[0]] == [0, 1, 2]
        assert [s.index for s in segs[1]] == [3, 4]

    def test_interleaved_none_z_height_does_not_break_or_mask_reset(self) -> None:
        stats = [
            make_layer(0, z_height=0.2),
            LayerStats(0, None, 0.2, 0.0, 0.0, 0.0, 0.0),
            make_layer(2, z_height=0.6),
            LayerStats(3, None, 0.2, 0.0, 0.0, 0.0, 0.0),
            make_layer(4, z_height=0.2),  # drops below prev_z=0.6 -> new segment
        ]
        segs = partition_z_segments(stats)
        assert len(segs) == 2
        assert [len(segs[0]), len(segs[1])] == [4, 1]

    def test_single_layer_returns_single_segment(self) -> None:
        stats = [make_layer(0, z_height=0.2)]
        segs = partition_z_segments(stats)
        assert len(segs) == 1
        assert [s.index for s in segs[0]] == [0]

    def test_leading_and_all_none_z_height_stay_single_segment(self) -> None:
        leading_none = [
            LayerStats(0, None, 0.2, 0.0, 0.0, 0.0, 0.0),
            make_layer(1, z_height=0.4),
            make_layer(2, z_height=0.6),
        ]
        segs = partition_z_segments(leading_none)
        assert len(segs) == 1
        assert [s.index for s in segs[0]] == [0, 1, 2]

        all_none = [
            LayerStats(0, None, 0.2, 0.0, 0.0, 0.0, 0.0),
            LayerStats(1, None, 0.2, 0.0, 0.0, 0.0, 0.0),
        ]
        all_none_segs = partition_z_segments(all_none)
        assert len(all_none_segs) == 1
        assert [s.index for s in all_none_segs[0]] == [0, 1]


class TestDetectTransitionLayers:
    def test_bottom_shell_never_flagged(self) -> None:
        cfg = HullGuardConfig()
        stats = [
            make_layer(0, solid_infill_e=0.0, total_solid_e=25.0, sparse_infill_e=0.0),
            make_layer(1, solid_infill_e=30.0, total_solid_e=30.0, sparse_infill_e=0.0),
            make_layer(2, solid_infill_e=30.0, total_solid_e=30.0, sparse_infill_e=0.0),
        ]
        assert detect_transition_layers(stats, cfg) == set()

    def test_sparse_to_solid_and_bridge_lookback(self) -> None:
        cfg = HullGuardConfig(propagate_layers=1)
        # Direct sparse -> solid
        stats_direct = [
            make_layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            make_layer(2, solid_infill_e=25.0, total_solid_e=25.0),
            make_layer(3, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_direct, cfg) == {2, 3}

        # Sparse -> exterior Bridge (internal_bridge_e=0) -> solid: only solid layer flagged
        stats_bridge = [
            make_layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            make_layer(
                2, bridge_e=10.0, sparse_infill_e=0.0, total_solid_e=0.0, internal_bridge_e=0.0
            ),
            make_layer(3, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_bridge, cfg) == {3}

        # Sparse -> Internal Bridge -> solid: Internal Bridge layer is also flagged when enabled
        stats_internal_bridge = [
            make_layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            make_layer(
                2, bridge_e=10.0, internal_bridge_e=10.0, sparse_infill_e=0.0, total_solid_e=0.0
            ),
            make_layer(3, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_internal_bridge, cfg) == {2, 3}
        assert detect_transition_layers(
            stats_internal_bridge,
            HullGuardConfig(propagate_layers=1, attenuate_transition_bridges=False),
        ) == {3}
        assert detect_transition_layers(
            stats_internal_bridge,
            HullGuardConfig(
                propagate_layers=1,
                attenuate_transition_bridges=True,
                excluded_surface_types=("Top surface", "Bottom surface", "Internal bridge"),
            ),
        ) == {3}
        assert detect_transition_layers(
            stats_internal_bridge,
            HullGuardConfig(
                propagate_layers=1,
                attenuate_transition_bridges=True,
                excluded_surface_types=("Top surface", "Bottom surface", "internal bridge"),
            ),
        ) == {3}

    def test_infill_combination_zero_sparse_odd_layer_lookback(self) -> None:
        cfg = HullGuardConfig(propagate_layers=1)
        stats = [
            make_layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=8.0, total_solid_e=0.0),
            make_layer(2, sparse_infill_e=0.0, total_solid_e=1.5),  # infill_combination odd layer
            make_layer(3, solid_infill_e=25.0, total_solid_e=25.0),
            make_layer(4, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats, cfg) == {3, 4}

    def test_sloped_deck_bridge_with_colocated_sparse_infill(self) -> None:
        # Bridge layer also has >= 0.5 mm sparse infill; total_solid_e excludes bridge_e (0.0)
        cfg = HullGuardConfig()
        stats = [
            make_layer(0, solid_infill_e=0.0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            make_layer(2, bridge_e=12.0, sparse_infill_e=2.0, total_solid_e=0.0),
            make_layer(3, solid_infill_e=24.0, total_solid_e=29.0),
        ]
        assert detect_transition_layers(stats, cfg) == {3}

    def test_non_cascading_and_bounded_propagation(self) -> None:
        stats = [
            make_layer(0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=4.0, total_solid_e=0.0),
            make_layer(2, solid_infill_e=25.0, total_solid_e=25.0),
            make_layer(3, solid_infill_e=25.0, total_solid_e=25.0),
            make_layer(4, solid_infill_e=25.0, total_solid_e=25.0),
            make_layer(5, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats, HullGuardConfig(propagate_layers=1)) == {2, 3}
        assert detect_transition_layers(stats, HullGuardConfig(propagate_layers=0)) == {2}

        # Stops early when next layer solid_infill_e drops below min_solid_e_mm
        stats_short = [
            make_layer(0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=4.0, total_solid_e=0.0),
            make_layer(2, solid_infill_e=25.0, total_solid_e=25.0),
            make_layer(3, solid_infill_e=5.0, total_solid_e=5.0),
            make_layer(4, solid_infill_e=25.0, total_solid_e=25.0),
        ]
        assert detect_transition_layers(stats_short, HullGuardConfig(propagate_layers=3)) == {2}

    def test_by_object_returns_global_indices_and_isolates_segments(self) -> None:
        cfg = HullGuardConfig(propagate_layers=1)
        stats: list[LayerStats] = []
        # Object 1: layers 0..49, ends with sparse infill at index 49
        for i in range(49):
            stats.append(
                make_layer(
                    i, z_height=round((i + 1) * 0.2, 4), total_solid_e=0.0, sparse_infill_e=0.0
                )
            )
        stats.append(make_layer(49, z_height=10.0, sparse_infill_e=6.0, total_solid_e=0.0))
        # Object 2 starts at global index 50 (z resets to 0.2) with solid L50 (must NOT flag!),
        # then sparse at 51, solid transition at 52 & 53
        stats.append(make_layer(50, z_height=0.2, solid_infill_e=30.0, total_solid_e=30.0))
        stats.append(make_layer(51, z_height=0.4, sparse_infill_e=5.0, total_solid_e=0.0))
        stats.append(make_layer(52, z_height=0.6, solid_infill_e=25.0, total_solid_e=25.0))
        stats.append(make_layer(53, z_height=0.8, solid_infill_e=25.0, total_solid_e=25.0))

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
            HullGuardConfig(preserve_top_backing_layer=False, attenuate_transition_bridges=False),
        ) == {4, 5}

        with (FIXTURES_DIR / "benchy_bambu.gcode").open(encoding="utf-8") as fh:
            b_stats, _ = analyze_stream(fh, cfg)
        assert detect_transition_layers(b_stats, cfg) == {2}

    def test_top_backing_protection_and_graduated_flow_decay(self) -> None:
        stats = [
            make_layer(0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            make_layer(2, bridge_e=50.0, internal_bridge_e=50.0, total_solid_e=0.0),
            # Layer 3 has tiny 0.3 mm Top surface sliver -> must NOT protect Layer 2!
            make_layer(3, solid_infill_e=50.0, total_solid_e=50.3, top_surface_e=0.3),
            make_layer(4, solid_infill_e=50.0, total_solid_e=50.0),
            make_layer(5, solid_infill_e=50.0, total_solid_e=50.0),
            make_layer(6, solid_infill_e=1.0, total_solid_e=40.0, top_surface_e=39.0),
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
