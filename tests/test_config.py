"""Unit tests for HullGuard Slice 1: schemas, configuration validation, and hashing."""

from __future__ import annotations

import dataclasses
import json
import math
import pytest

import hullguard
from hullguard import (
    ExtrusionMode,
    HullGuardConfig,
    LayerStats,
    PipelineResult,
    PipelineStatus,
    RewriteCounters,
    RewriteState,
)


def test_version_and_exports() -> None:
    assert hullguard.__version__ == "0.0.3"
    assert ExtrusionMode.ABSOLUTE.value == "M82"
    assert ExtrusionMode.RELATIVE.value == "M83"
    assert PipelineStatus.APPLIED.value == "applied"
    assert PipelineStatus.SKIPPED.value == "skipped"


def test_default_config_values() -> None:
    cfg = HullGuardConfig()
    assert cfg.enabled is True
    assert cfg.min_solid_e_mm == 15.0
    assert cfg.solid_jump_ratio == 2.5
    assert cfg.min_prev_sparse_e_mm == 0.5
    assert cfg.propagate_layers == 2
    assert cfg.enable_flow_attenuation is True
    assert cfg.attenuate_transition_bridges is True
    assert cfg.preserve_top_backing_layer is True
    assert cfg.enable_graduated_flow_decay is True
    assert cfg.solid_flow_mult == 0.90
    assert cfg.m82_resync_mode == "local_g92"
    assert cfg.target_solid_types == ("Internal solid infill",)
    assert cfg.excluded_surface_types == ("Top surface", "Bottom surface")
    assert cfg.enable_speed_smoothing is False
    assert cfg.max_z_speed_step_mm_s == 20.0
    assert cfg.min_outer_wall_speed_mm_s == 10.0
    assert cfg.min_speed_anchor_layer == 1
    assert cfg.outer_wall_types == ("Outer wall",)
    assert cfg.emit_debug_comments is False


@pytest.mark.parametrize(
    ("field_name", "low", "high"),
    [
        ("min_solid_e_mm", 0.1, 10000.0),
        ("solid_jump_ratio", 1.1, 50.0),
        ("min_prev_sparse_e_mm", 0.0, 10000.0),
        ("solid_flow_mult", 0.75, 1.00),
        ("max_z_speed_step_mm_s", 1.0, 500.0),
        ("min_outer_wall_speed_mm_s", 1.0, 500.0),
        ("propagate_layers", 0, 10),
        ("min_speed_anchor_layer", 0, 10),
    ],
)
def test_inclusive_bounds_accepted(field_name: str, low: float, high: float) -> None:
    cfg_low = HullGuardConfig(**{field_name: low})
    cfg_high = HullGuardConfig(**{field_name: high})
    assert getattr(cfg_low, field_name) == low
    assert getattr(cfg_high, field_name) == high


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("min_solid_e_mm", 0.09),
        ("min_solid_e_mm", 10000.1),
        ("solid_jump_ratio", 1.09),
        ("solid_jump_ratio", 50.1),
        ("min_prev_sparse_e_mm", -0.01),
        ("min_prev_sparse_e_mm", 10000.1),
        ("solid_flow_mult", 0.74),
        ("solid_flow_mult", 1.01),
        ("max_z_speed_step_mm_s", 0.99),
        ("max_z_speed_step_mm_s", 500.1),
        ("min_outer_wall_speed_mm_s", 0.99),
        ("min_outer_wall_speed_mm_s", 500.1),
        ("propagate_layers", -1),
        ("propagate_layers", 11),
        ("min_speed_anchor_layer", -1),
        ("min_speed_anchor_layer", 11),
    ],
)
def test_out_of_range_numeric_fields_raise_value_error(
    field_name: str, bad_value: float
) -> None:
    with pytest.raises(ValueError):
        HullGuardConfig(**{field_name: bad_value})


@pytest.mark.parametrize(
    "field_name",
    [
        "min_solid_e_mm",
        "solid_jump_ratio",
        "min_prev_sparse_e_mm",
        "solid_flow_mult",
        "max_z_speed_step_mm_s",
        "min_outer_wall_speed_mm_s",
    ],
)
@pytest.mark.parametrize(
    "bad_value",
    [math.nan, math.inf, -math.inf, True, False, "15.0", None, [15.0]],
)
def test_float_fields_reject_non_finite_bool_and_wrong_types(
    field_name: str, bad_value: object
) -> None:
    with pytest.raises(ValueError):
        HullGuardConfig(**{field_name: bad_value})  # type: ignore[arg-type]


@pytest.mark.parametrize("field_name", ["propagate_layers", "min_speed_anchor_layer"])
@pytest.mark.parametrize("bad_value", [True, False, 1.0, 1.5, "1", None])
def test_int_fields_reject_bool_float_and_wrong_types(
    field_name: str, bad_value: object
) -> None:
    with pytest.raises(ValueError):
        HullGuardConfig(**{field_name: bad_value})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "field_name",
    [
        "enabled",
        "enable_flow_attenuation",
        "attenuate_transition_bridges",
        "preserve_top_backing_layer",
        "enable_graduated_flow_decay",
        "enable_speed_smoothing",
        "emit_debug_comments",
    ],
)
@pytest.mark.parametrize("bad_value", [0, 1, "true", None, []])
def test_bool_fields_reject_non_bool(field_name: str, bad_value: object) -> None:
    with pytest.raises(ValueError):
        HullGuardConfig(**{field_name: bad_value})  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_mode", ["invalid", "", None, 123, "LOCAL_G92"])
def test_m82_resync_mode_validation(bad_mode: object) -> None:
    with pytest.raises(ValueError):
        HullGuardConfig(m82_resync_mode=bad_mode)  # type: ignore[arg-type]


def test_m82_resync_mode_offset_propagate_accepted() -> None:
    cfg = HullGuardConfig(m82_resync_mode="offset_propagate")
    assert cfg.m82_resync_mode == "offset_propagate"


def test_tuple_fields_validation_and_disjointness() -> None:
    # Empty excluded_surface_types is allowed
    cfg = HullGuardConfig(excluded_surface_types=())
    assert cfg.excluded_surface_types == ()

    # target_solid_types and outer_wall_types must be non-empty
    with pytest.raises(ValueError):
        HullGuardConfig(target_solid_types=())
    with pytest.raises(ValueError):
        HullGuardConfig(outer_wall_types=())

    # Blank or untrimmed or non-string entries rejected
    with pytest.raises(ValueError):
        HullGuardConfig(target_solid_types=("",))
    with pytest.raises(ValueError):
        HullGuardConfig(target_solid_types=(" Internal solid infill",))
    with pytest.raises(ValueError):
        HullGuardConfig(outer_wall_types=("Outer wall ",))
    with pytest.raises(ValueError):
        HullGuardConfig(excluded_surface_types=(123,))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        HullGuardConfig(target_solid_types=["Internal solid infill"])  # type: ignore[arg-type]

    # Overlapping target_solid_types and excluded_surface_types rejected (case-insensitive)
    with pytest.raises(ValueError, match="disjoint"):
        HullGuardConfig(
            target_solid_types=("Internal solid infill", "top surface"),
            excluded_surface_types=("Top surface", "Bottom surface"),
        )


def test_from_mapping_to_dict_and_config_hash() -> None:
    raw = {
        "min_solid_e_mm": 20,  # int accepted and normalized to float
        "solid_flow_mult": 0.92,
        "enable_speed_smoothing": True,
        "m82_resync_mode": "offset_propagate",
        "target_solid_types": ["Internal solid infill"],
        "outer_wall_types": ["Outer wall", "Overhang wall"],
    }
    cfg = HullGuardConfig.from_mapping(raw)
    assert isinstance(cfg.min_solid_e_mm, float)
    assert cfg.min_solid_e_mm == 20.0
    assert cfg.target_solid_types == ("Internal solid infill",)
    assert cfg.outer_wall_types == ("Outer wall", "Overhang wall")

    serialized = cfg.to_dict()
    assert isinstance(serialized["target_solid_types"], list)
    assert isinstance(serialized["excluded_surface_types"], list)
    assert isinstance(serialized["outer_wall_types"], list)

    # JSON round-trip preserves exact config and hash
    round_tripped = HullGuardConfig.from_mapping(json.loads(json.dumps(serialized)))
    assert round_tripped == cfg
    assert round_tripped.config_hash() == cfg.config_hash()
    assert len(cfg.config_hash()) == 8

    # Hash is sensitive to parameter changes and invariant across int vs float
    cfg_int = HullGuardConfig(min_solid_e_mm=15)
    cfg_flt = HullGuardConfig(min_solid_e_mm=15.0)
    assert cfg_int.config_hash() == cfg_flt.config_hash()
    assert HullGuardConfig(solid_flow_mult=0.85).config_hash() != cfg_flt.config_hash()


@pytest.mark.parametrize("bad_payload", [[], None, "not-a-dict", 42, True])
def test_from_mapping_rejects_non_mapping(bad_payload: object) -> None:
    with pytest.raises(ValueError, match="mapping"):
        HullGuardConfig.from_mapping(bad_payload)


def test_from_mapping_rejects_unknown_keys_and_bad_list_types() -> None:
    with pytest.raises(ValueError, match="Unknown"):
        HullGuardConfig.from_mapping({"typo_key": 123})

    with pytest.raises(ValueError, match="list or tuple"):
        HullGuardConfig.from_mapping({"target_solid_types": "Internal solid infill"})

    with pytest.raises(ValueError, match="list or tuple"):
        HullGuardConfig.from_mapping({"excluded_surface_types": 123})


def test_models_defaults_and_immutability() -> None:
    state = RewriteState()
    assert state.extrusion_mode is ExtrusionMode.ABSOLUTE
    assert state.explicit_e_mode is False
    assert state.xyz_relative is False
    assert state.current_type == ""
    assert state.cur_x is None
    assert state.cur_y is None
    assert state.in_e == 0.0
    assert state.out_e == 0.0
    assert state.needs_m82_resync is False
    assert state.intended_modal_f is None
    assert state.emitted_modal_f is None

    counters = RewriteCounters()
    assert counters.moves_flow_scaled == 0
    assert counters.moves_speed_capped == 0
    assert counters.g92_resyncs_emitted == 0

    stats = LayerStats(
        index=0,
        z_height=0.2,
        layer_height=0.2,
        solid_infill_e=0.0,
        total_solid_e=25.0,
        sparse_infill_e=0.0,
        bridge_e=0.0,
        outer_wall_nominal_f=3600.0,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        stats.index = 1  # type: ignore[misc]

    res = PipelineResult(status=PipelineStatus.SKIPPED, reason="No transition layers")
    assert res.layers_flagged == ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.reason = "changed"  # type: ignore[misc]
