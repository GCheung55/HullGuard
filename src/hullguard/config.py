"""Configuration schema, validation, serialization, and hashing for HullGuard."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any, Literal

M82ResyncMode = Literal["local_g92", "offset_propagate"]

_VALID_RESYNC_MODES: frozenset[str] = frozenset({"local_g92", "offset_propagate"})

_FLOAT_BOUNDS: dict[str, tuple[float, float]] = {
    "min_solid_e_mm": (0.1, 10000.0),
    "solid_jump_ratio": (1.1, 50.0),
    "min_prev_sparse_e_mm": (0.0, 10000.0),
    "solid_flow_mult": (0.75, 1.00),
    "max_z_speed_step_mm_s": (1.0, 500.0),
    "min_outer_wall_speed_mm_s": (1.0, 500.0),
}

_INT_BOUNDS: dict[str, tuple[int, int]] = {
    "propagate_layers": (0, 10),
    "min_speed_anchor_layer": (0, 10),
}

_BOOL_FIELDS: tuple[str, ...] = (
    "enabled",
    "enable_flow_attenuation",
    "attenuate_transition_bridges",
    "preserve_top_backing_layer",
    "enable_graduated_flow_decay",
    "enable_speed_smoothing",
    "emit_debug_comments",
)

_TUPLE_FIELDS: tuple[str, ...] = (
    "target_solid_types",
    "excluded_surface_types",
    "outer_wall_types",
)

_NON_EMPTY_TUPLE_FIELDS: frozenset[str] = frozenset(
    {"target_solid_types", "outer_wall_types"}
)


def _validate_bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a bool, got {type(value).__name__}")
    return value


def _validate_int(name: str, value: Any, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an int, got {type(value).__name__}")
    if value < low or value > high:
        raise ValueError(f"{name} must be within [{low}, {high}], got {value}")
    return value


def _validate_float(name: str, value: Any, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {type(value).__name__}")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if fval < low or fval > high:
        raise ValueError(f"{name} must be within [{low}, {high}], got {fval}")
    return fval


def _validate_str_tuple(
    name: str, value: Any, *, allow_empty: bool
) -> tuple[str, ...]:
    if not isinstance(value, tuple):
        raise ValueError(f"{name} must be a tuple of strings, got {type(value).__name__}")
    if not allow_empty and len(value) == 0:
        raise ValueError(f"{name} must not be empty")
    for idx, item in enumerate(value):
        if not isinstance(item, str) or not item or item != item.strip():
            raise ValueError(
                f"{name}[{idx}] must be a non-empty stripped string, got {item!r}"
            )
    return value


@dataclass(frozen=True)
class HullGuardConfig:
    """Validated, immutable configuration for HullGuard."""

    enabled: bool = True
    # Transition detection
    min_solid_e_mm: float = 15.0
    solid_jump_ratio: float = 2.5
    min_prev_sparse_e_mm: float = 0.5
    propagate_layers: int = 2
    # Flow attenuation
    enable_flow_attenuation: bool = True
    attenuate_transition_bridges: bool = True
    preserve_top_backing_layer: bool = True
    enable_graduated_flow_decay: bool = True
    solid_flow_mult: float = 0.90
    m82_resync_mode: M82ResyncMode = "local_g92"
    target_solid_types: tuple[str, ...] = ("Internal solid infill",)
    excluded_surface_types: tuple[str, ...] = ("Top surface", "Bottom surface")
    # Layer-to-layer outer-wall XY speed ramping (opt-in)
    enable_speed_smoothing: bool = False
    max_z_speed_step_mm_s: float = 20.0
    min_outer_wall_speed_mm_s: float = 10.0
    min_speed_anchor_layer: int = 1
    outer_wall_types: tuple[str, ...] = ("Outer wall",)
    # Diagnostics
    emit_debug_comments: bool = False

    def __post_init__(self) -> None:
        for name in _BOOL_FIELDS:
            _validate_bool(name, getattr(self, name))

        for name, (low, high) in _FLOAT_BOUNDS.items():
            normalized = _validate_float(name, getattr(self, name), low, high)
            object.__setattr__(self, name, normalized)

        for name, (low, high) in _INT_BOUNDS.items():
            _validate_int(name, getattr(self, name), low, high)

        if not isinstance(self.m82_resync_mode, str) or (
            self.m82_resync_mode not in _VALID_RESYNC_MODES
        ):
            raise ValueError(
                f"m82_resync_mode must be one of {sorted(_VALID_RESYNC_MODES)}, "
                f"got {self.m82_resync_mode!r}"
            )

        for name in _TUPLE_FIELDS:
            _validate_str_tuple(
                name,
                getattr(self, name),
                allow_empty=name not in _NON_EMPTY_TUPLE_FIELDS,
            )

        overlap = {t.casefold() for t in self.target_solid_types} & {
            t.casefold() for t in self.excluded_surface_types
        }
        if overlap:
            raise ValueError(
                f"target_solid_types and excluded_surface_types must be disjoint; "
                f"overlapping entries: {sorted(overlap)}"
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a JSON-compatible dictionary."""
        result: dict[str, Any] = {}
        for f in fields(self):
            val = getattr(self, f.name)
            result[f.name] = list(val) if isinstance(val, tuple) else val
        return result

    def config_hash(self) -> str:
        """Compute deterministic 8-char SHA-256 hash over canonical sorted JSON."""
        canonical = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()[:8]

    @classmethod
    def from_mapping(cls, data: Any) -> HullGuardConfig:
        """Construct a validated `HullGuardConfig` from a JSON-decoded mapping.

        Raises `ValueError` for non-mappings, unknown keys, type mismatches, or
        out-of-range values so callers can catch `ValueError` uniformly.
        """
        if not isinstance(data, Mapping):
            raise ValueError(
                f"Configuration payload must be a JSON object/mapping, "
                f"got {type(data).__name__}"
            )

        known_fields = {f.name for f in fields(cls)}
        unknown = sorted(set(data.keys()) - known_fields)
        if unknown:
            raise ValueError(f"Unknown configuration keys: {unknown}")

        kwargs: dict[str, Any] = {}
        for key, value in data.items():
            if key in _TUPLE_FIELDS:
                if not isinstance(value, (list, tuple)):
                    raise ValueError(
                        f"{key} must be a list or tuple of strings, "
                        f"got {type(value).__name__}"
                    )
                kwargs[key] = tuple(value)
            else:
                kwargs[key] = value

        return cls(**kwargs)
