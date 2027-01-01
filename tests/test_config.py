"""Unit tests for HullGuard Slice 1: schemas, configuration validation, and hashing."""

from __future__ import annotations

import dataclasses
import json
import math
import re
import tomllib
from typing import Any

import pytest

import hullguard
import hullguard._version
from hullguard import (
    ExtrusionMode,
    HullGuardConfig,
    LayerStats,
    PipelineResult,
    PipelineStatus,
    RewriteCounters,
    RewriteState,
    migrate_config,
)
from hullguard.config import DEPRECATED_CONFIG_KEYS, config_validation_metadata
from tests._helpers import REPO_ROOT


def test_version_and_exports() -> None:
    pyproject_path = REPO_ROOT / "pyproject.toml"
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    project = pyproject["project"]
    assert "version" not in project
    assert "version" in project["dynamic"]
    assert pyproject["tool"]["hatch"]["version"]["path"] == "src/hullguard/_version.py"
    assert "optional-dependencies" not in project
    assert {"dev", "ui"} <= set(pyproject["dependency-groups"])
    assert hullguard.__version__ == hullguard._version.__version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", hullguard.__version__)
    assert ExtrusionMode.ABSOLUTE.value == "M82"
    assert ExtrusionMode.RELATIVE.value == "M83"
    assert PipelineStatus.APPLIED.value == "applied"
    assert PipelineStatus.SKIPPED.value == "skipped"


def test_default_config_values() -> None:
    cfg = HullGuardConfig()
    assert len(dataclasses.fields(HullGuardConfig)) == 13
    assert cfg.enabled is True
    assert cfg.min_solid_e_mm == 15.0
    assert cfg.solid_jump_ratio == 2.5
    assert cfg.min_prev_sparse_e_mm == 0.5
    assert cfg.propagate_layers == 2
    assert cfg.attenuate_transition_bridges is True
    assert cfg.preserve_top_backing_layer is True
    assert cfg.enable_graduated_flow_decay is True
    assert cfg.solid_flow_mult == 0.90
    assert cfg.m82_resync_mode == "local_g92"
    assert cfg.target_solid_types == ("Internal solid infill",)
    assert cfg.excluded_surface_types == ("Top surface", "Bottom surface")
    assert cfg.emit_debug_comments is False


@pytest.mark.parametrize(
    ("field_name", "low", "high"),
    [
        ("min_solid_e_mm", 0.1, 10000.0),
        ("solid_jump_ratio", 1.1, 50.0),
        ("min_prev_sparse_e_mm", 0.0, 10000.0),
        ("solid_flow_mult", 0.75, 1.00),
        ("propagate_layers", 0, 10),
    ],
)
def test_inclusive_bounds_accepted(field_name: str, low: float, high: float) -> None:
    low_kwargs: dict[str, Any] = {field_name: low}
    high_kwargs: dict[str, Any] = {field_name: high}
    cfg_low = HullGuardConfig(**low_kwargs)
    cfg_high = HullGuardConfig(**high_kwargs)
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
        ("propagate_layers", -1),
        ("propagate_layers", 11),
    ],
)
def test_out_of_range_numeric_fields_raise_value_error(field_name: str, bad_value: float) -> None:
    bad_kwargs: dict[str, Any] = {field_name: bad_value}
    with pytest.raises(ValueError):
        HullGuardConfig(**bad_kwargs)


@pytest.mark.parametrize(
    "field_name",
    [
        "min_solid_e_mm",
        "solid_jump_ratio",
        "min_prev_sparse_e_mm",
        "solid_flow_mult",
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


@pytest.mark.parametrize(
    ("field_name", "low", "high"),
    [
        ("min_solid_e_mm", 0.1, 10000.0),
        ("solid_jump_ratio", 1.1, 50.0),
        ("min_prev_sparse_e_mm", 0.0, 10000.0),
        ("solid_flow_mult", 0.75, 1.0),
    ],
)
@pytest.mark.parametrize(
    "oversized_value",
    [
        pytest.param(10**309, id="10**309"),
        pytest.param(-(10**309), id="-10**309"),
        pytest.param(10**5000, id="10**5000"),
        pytest.param(-(10**5000), id="-10**5000"),
    ],
)
def test_float_fields_reject_oversized_integers_with_bounded_value_error(
    field_name: str, low: float, high: float, oversized_value: int
) -> None:
    expected = f"{field_name} must be finite and within [{low}, {high}]"
    kwargs: dict[str, Any] = {field_name: oversized_value}

    with pytest.raises(ValueError) as direct_exc:
        HullGuardConfig(**kwargs)
    assert str(direct_exc.value) == expected
    assert isinstance(direct_exc.value.__cause__, OverflowError)

    with pytest.raises(ValueError) as mapping_exc:
        HullGuardConfig.from_mapping({field_name: oversized_value})
    assert str(mapping_exc.value) == expected
    assert isinstance(mapping_exc.value.__cause__, OverflowError)


@pytest.mark.parametrize("field_name", ["propagate_layers"])
@pytest.mark.parametrize("bad_value", [True, False, 1.0, 1.5, "1", None])
def test_int_fields_reject_bool_float_and_wrong_types(field_name: str, bad_value: object) -> None:
    with pytest.raises(ValueError):
        HullGuardConfig(**{field_name: bad_value})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "field_name",
    [
        "enabled",
        "attenuate_transition_bridges",
        "preserve_top_backing_layer",
        "enable_graduated_flow_decay",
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

    # target_solid_types must be non-empty
    with pytest.raises(ValueError):
        HullGuardConfig(target_solid_types=())

    # Blank or untrimmed or non-string entries rejected
    with pytest.raises(ValueError):
        HullGuardConfig(target_solid_types=("",))
    with pytest.raises(ValueError):
        HullGuardConfig(target_solid_types=(" Internal solid infill",))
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
        "m82_resync_mode": "offset_propagate",
        "target_solid_types": ["Internal solid infill"],
    }
    cfg = HullGuardConfig.from_mapping(raw)
    assert isinstance(cfg.min_solid_e_mm, float)
    assert cfg.min_solid_e_mm == 20.0
    assert cfg.target_solid_types == ("Internal solid infill",)

    serialized = cfg.to_dict()
    assert isinstance(serialized["target_solid_types"], list)
    assert isinstance(serialized["excluded_surface_types"], list)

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


def test_migrate_config_semantics_and_fail_closed_unknown_keys() -> None:
    raw = {
        "enabled": True,
        "enable_flow_attenuation": False,
        "enable_speed_smoothing": True,
        "solid_flow_mult": 0.85,
    }
    snapshot = dict(raw)
    cleaned, removed = migrate_config(raw)
    assert raw == snapshot  # Input mapping must not be mutated
    assert cleaned == {"enabled": False, "solid_flow_mult": 0.85}
    assert removed == ["enable_flow_attenuation", "enable_speed_smoothing"]

    # Omitted `enabled` still folds `enable_flow_attenuation=False` -> `enabled=False`
    cleaned_omitted, removed_omitted = migrate_config({"enable_flow_attenuation": False})
    assert cleaned_omitted == {"enabled": False}
    assert removed_omitted == ["enable_flow_attenuation"]

    # `enable_flow_attenuation=True` does not override explicit `enabled=False`
    cleaned_preserve, _ = migrate_config({"enabled": False, "enable_flow_attenuation": True})
    assert cleaned_preserve == {"enabled": False}

    # All 6 deprecated keys are stripped cleanly
    all_deprecated = {key: True for key in DEPRECATED_CONFIG_KEYS}
    assert len(DEPRECATED_CONFIG_KEYS) == 6
    cleaned_all, removed_all = migrate_config(all_deprecated)
    assert cleaned_all == {}
    assert removed_all == sorted(DEPRECATED_CONFIG_KEYS)

    # Unrecognized non-deprecated keys remain intact so from_mapping stays fail-closed
    cleaned_typo, removed_typo = migrate_config({"enable_speed_smoothing": False, "typo_key": 123})
    assert removed_typo == ["enable_speed_smoothing"]
    assert cleaned_typo == {"typo_key": 123}
    with pytest.raises(ValueError, match="Unknown"):
        HullGuardConfig.from_mapping(cleaned_typo)

    with pytest.raises(ValueError, match="mapping"):
        migrate_config(["not-a-mapping"])  # type: ignore[arg-type]


def test_config_validation_metadata_structure_and_parity() -> None:
    meta = config_validation_metadata()
    round_tripped = json.loads(json.dumps(meta))
    assert round_tripped == meta

    field_names = [f.name for f in dataclasses.fields(HullGuardConfig)]
    assert list(meta["fields"].keys()) == field_names
    assert len(meta["fields"]) == 13

    defaults = HullGuardConfig().to_dict()
    for name in field_names:
        assert meta["fields"][name]["default"] == defaults[name]

    assert meta["fields"]["enabled"] == {"default": True, "kind": "bool"}
    assert meta["fields"]["propagate_layers"] == {
        "default": 2,
        "kind": "int",
        "min_val": 0,
        "max_val": 10,
    }
    assert meta["fields"]["solid_flow_mult"] == {
        "default": 0.9,
        "kind": "float",
        "min_val": 0.75,
        "max_val": 1.0,
    }
    assert meta["fields"]["m82_resync_mode"] == {
        "default": "local_g92",
        "kind": "enum",
        "choices": ["local_g92", "offset_propagate"],
    }
    assert meta["fields"]["target_solid_types"] == {
        "default": ["Internal solid infill"],
        "kind": "str_list",
        "allow_empty": False,
    }
    assert meta["fields"]["excluded_surface_types"] == {
        "default": ["Top surface", "Bottom surface"],
        "kind": "str_list",
        "allow_empty": True,
    }
    assert meta["cross_field_rules"] == [
        {
            "rule": "disjoint_casefold",
            "fields": ["target_solid_types", "excluded_surface_types"],
        }
    ]
    assert meta["deprecated_keys"] == sorted(DEPRECATED_CONFIG_KEYS)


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

    counters = RewriteCounters()
    assert counters.moves_flow_scaled == 0
    assert counters.g92_resyncs_emitted == 0

    stats = LayerStats(
        index=0,
        z_height=0.2,
        layer_height=0.2,
        solid_infill_e=0.0,
        total_solid_e=25.0,
        sparse_infill_e=0.0,
        bridge_e=0.0,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        stats.index = 1  # type: ignore[misc]

    res = PipelineResult(status=PipelineStatus.SKIPPED, reason="No transition layers")
    assert res.layers_flagged == ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.reason = "changed"  # type: ignore[misc]
