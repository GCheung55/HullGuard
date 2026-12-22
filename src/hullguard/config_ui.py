"""Offline UI schema metadata and static HTML renderer for HullGuard configuration."""

from __future__ import annotations

import functools
import json
from importlib import resources
from pathlib import Path
from typing import Any

from hullguard.config import config_validation_metadata

_SCHEMA_PLACEHOLDER = "__HULLGUARD_SCHEMA_JSON__"


@functools.lru_cache(maxsize=1)
def _read_bundled_template() -> str:
    try:
        return (
            resources.files("hullguard")
            .joinpath("assets/config_ui.html")
            .read_text(encoding="utf-8")
        )
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            "Bundled Config UI template 'hullguard/assets/config_ui.html' is missing. "
            "Run `python scripts/dev.py ui-build` to build it before running HullGuard."
        ) from exc


_EXPERT_TYPE_CAUTION = (
    "Only modify these OrcaSlicer ;TYPE: / ; FEATURE: names if you inspect your G-code "
    "comments—mismatched or overlapping names can disable detection or affect visible surfaces."
)

UI_FIELD_META: dict[str, dict[str, Any]] = {
    "enabled": {
        "tier": "primary",
        "group": "Primary Tuning",
        "label": "Enable HullGuard",
        "description": (
            "Master switch to activate or bypass HullGuard flow attenuation during slicing."
        ),
        "caution": None,
    },
    "solid_flow_mult": {
        "tier": "primary",
        "group": "Primary Tuning",
        "label": "Solid Infill Flow Multiplier",
        "description": (
            "Multiplies extrusion flow on transition solid-infill layers (0.75\u20131.00). "
            "Lower values relieve outward hull bulge."
        ),
        "caution": None,
        "step": 0.01,
    },
    "propagate_layers": {
        "tier": "primary",
        "group": "Primary Tuning",
        "label": "Propagate Layers",
        "description": (
            "Additional layers above each sparse-to-solid transition to continue "
            "attenuating flow (0\u201310)."
        ),
        "caution": None,
        "step": 1,
    },
    "attenuate_transition_bridges": {
        "tier": "advanced",
        "group": "Flow & Resync",
        "label": "Attenuate transition bridges",
        "description": (
            "Apply flow attenuation to internal bridge layers that directly cap sparse infill."
        ),
        "caution": None,
    },
    "preserve_top_backing_layer": {
        "tier": "advanced",
        "group": "Flow & Resync",
        "label": "Preserve top-surface backing layer",
        "description": (
            "Keep full extrusion flow on the solid layer immediately supporting "
            "visible top surfaces."
        ),
        "caution": None,
    },
    "enable_graduated_flow_decay": {
        "tier": "advanced",
        "group": "Flow & Resync",
        "label": "Graduated flow decay",
        "description": (
            "Step flow multiplier linearly back toward 1.00 across propagated layers "
            "above the transition."
        ),
        "caution": None,
    },
    "m82_resync_mode": {
        "tier": "advanced",
        "group": "Flow & Resync",
        "label": "M82 Resync Mode",
        "description": (
            "Controls how absolute extruder E-positions are resynchronized after attenuated moves."
        ),
        "caution": None,
        "choice_labels": {
            "local_g92": "Local G92 resync (default)",
            "offset_propagate": "Propagate E offset",
        },
    },
    "min_solid_e_mm": {
        "tier": "advanced",
        "group": "Detection Thresholds",
        "label": "Minimum Solid Extrusion",
        "description": (
            "Minimum solid-infill filament extruded on a layer (mm) before it qualifies "
            "as a transition layer (0.1\u201310000.0 mm)."
        ),
        "caution": None,
        "step": 0.5,
    },
    "solid_jump_ratio": {
        "tier": "advanced",
        "group": "Detection Thresholds",
        "label": "Solid Jump Ratio",
        "description": (
            "Minimum ratio of current-layer to previous-layer solid extrusion required "
            "to trigger transition detection (1.1\u201350.0)."
        ),
        "caution": None,
        "step": 0.1,
    },
    "min_prev_sparse_e_mm": {
        "tier": "advanced",
        "group": "Detection Thresholds",
        "label": "Minimum Previous Sparse Extrusion",
        "description": (
            "Minimum sparse-infill extrusion on the preceding layer (mm) confirming "
            "a sparse-to-solid transition (0.0\u201310000.0 mm)."
        ),
        "caution": None,
        "step": 0.1,
    },
    "emit_debug_comments": {
        "tier": "advanced",
        "group": "Diagnostics",
        "label": "Emit debug G-code comments",
        "description": (
            "Write per-layer HullGuard flow multiplier and resync markers into the exported G-code."
        ),
        "caution": None,
    },
    "target_solid_types": {
        "tier": "advanced",
        "group": "Expert / Caution",
        "label": "Target solid feature types",
        "description": (
            "OrcaSlicer ;TYPE: / ; FEATURE: names treated as attenuatable internal solid infill "
            "(one entry per line, must remain non-empty)."
        ),
        "caution": _EXPERT_TYPE_CAUTION,
    },
    "excluded_surface_types": {
        "tier": "advanced",
        "group": "Expert / Caution",
        "label": "Excluded surface feature types",
        "description": (
            "OrcaSlicer surface ;TYPE: names never attenuated and excluded from target "
            "matching (one entry per line, disjoint from target types)."
        ),
        "caution": _EXPERT_TYPE_CAUTION,
    },
}


def build_ui_schema() -> dict[str, Any]:
    """Merge validation metadata from `config.py` with `UI_FIELD_META` for HTML embedding."""
    validation_meta = config_validation_metadata()
    raw_fields = validation_meta["fields"]

    ui_keys = set(UI_FIELD_META)
    config_keys = set(raw_fields)
    if ui_keys != config_keys:
        missing = sorted(config_keys - ui_keys)
        extra = sorted(ui_keys - config_keys)
        raise RuntimeError(
            f"UI_FIELD_META out of sync with HullGuardConfig (missing={missing}, extra={extra})"
        )

    ordered_fields: list[dict[str, Any]] = []
    for name, ui_meta in UI_FIELD_META.items():
        val_meta = raw_fields[name]
        entry: dict[str, Any] = {
            "name": name,
            "tier": ui_meta["tier"],
            "group": ui_meta["group"],
            "label": ui_meta["label"],
            "description": ui_meta["description"],
            "caution": ui_meta["caution"],
            "kind": val_meta["kind"],
            "default": val_meta["default"],
        }
        if "step" in ui_meta:
            entry["step"] = ui_meta["step"]
        if "min_val" in val_meta:
            entry["min_val"] = val_meta["min_val"]
        if "max_val" in val_meta:
            entry["max_val"] = val_meta["max_val"]
        if "allow_empty" in val_meta:
            entry["allow_empty"] = val_meta["allow_empty"]
        if val_meta["kind"] == "enum":
            choice_labels = ui_meta.get("choice_labels", {})
            entry["choices"] = [
                {"value": choice, "label": choice_labels.get(choice, choice)}
                for choice in val_meta["choices"]
            ]
        ordered_fields.append(entry)

    return {
        "schema_version": 1,
        "fields": ordered_fields,
        "cross_field_rules": validation_meta["cross_field_rules"],
        "deprecated_keys": validation_meta["deprecated_keys"],
    }


def _escape_json_for_script(raw_json: str) -> str:
    """Escape HTML-sensitive characters inside embedded JSON `<script>` blocks."""
    return raw_json.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def render_config_ui(*, template_path: Path | None = None) -> str:
    """Render the self-contained HTML configuration page with embedded UI schema."""
    if template_path is None:
        template_label = "hullguard/assets/config_ui.html"
        template = _read_bundled_template()
    else:
        template_label = str(template_path)
        template = template_path.read_text(encoding="utf-8")
    if _SCHEMA_PLACEHOLDER not in template:
        raise RuntimeError(
            f"Config UI template {template_label} missing placeholder {_SCHEMA_PLACEHOLDER}"
        )

    schema_json = json.dumps(build_ui_schema(), ensure_ascii=True)
    escaped_json = _escape_json_for_script(schema_json)
    return template.replace(_SCHEMA_PLACEHOLDER, escaped_json, 1)
