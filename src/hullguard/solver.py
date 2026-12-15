"""Z-segment partitioning and sparse-to-solid transition solver."""

from __future__ import annotations

from collections.abc import Sequence

from hullguard.config import HullGuardConfig
from hullguard.models import LayerStats


def partition_z_segments(stats: Sequence[LayerStats]) -> list[list[LayerStats]]:
    """Partition layer statistics into contiguous monotonic-Z segments.

    Starts a new segment whenever `layer.z_height` drops strictly below the
    previous non-None `z_height` (supporting OrcaSlicer `By Object` sequential
    prints without cross-object bleeding).
    """
    if not stats:
        return []

    segments: list[list[LayerStats]] = []
    current_segment: list[LayerStats] = []
    prev_z: float | None = None

    for layer in stats:
        if (
            layer.z_height is not None
            and prev_z is not None
            and layer.z_height < prev_z
            and current_segment
        ):
            segments.append(current_segment)
            current_segment = [layer]
        else:
            current_segment.append(layer)

        if layer.z_height is not None:
            prev_z = layer.z_height

    if current_segment:
        segments.append(current_segment)

    return segments


def diagnose_layer_flow_multipliers(
    stats: Sequence[LayerStats], cfg: HullGuardConfig
) -> tuple[dict[int, float], dict[int, str]]:
    """Compute per-layer flow multipliers and diagnostic status reasons."""
    multipliers: dict[int, float] = {}
    reasons: dict[int, str] = {}

    def _record_min(idx: int, mult: float, reason: str) -> None:
        if mult >= 1.0:
            return
        prev = multipliers.get(idx)
        multipliers[idx] = mult if prev is None else min(prev, mult)
        if reason == "PRIMARY" or idx not in reasons:
            reasons[idx] = reason

    for seg in partition_z_segments(stats):
        primary: list[int] = []
        for i in range(1, len(seg)):
            prev_idx: int | None
            if seg[i - 1].sparse_infill_e >= cfg.min_prev_sparse_e_mm:
                prev_idx = i - 1
            elif (
                i >= 2
                and seg[i - 2].sparse_infill_e >= cfg.min_prev_sparse_e_mm
                and (
                    seg[i - 1].bridge_e > 0.0
                    or (
                        seg[i - 1].sparse_infill_e < cfg.min_prev_sparse_e_mm
                        and seg[i - 1].total_solid_e < cfg.min_solid_e_mm
                    )
                )
            ):
                prev_idx = i - 2
            else:
                prev_idx = None

            if prev_idx is None:
                continue

            cur = seg[i]
            if cur.solid_infill_e < cfg.min_solid_e_mm:
                continue

            prev_total = max(seg[prev_idx].total_solid_e, 0.1)
            if cur.total_solid_e > prev_total * cfg.solid_jump_ratio:
                primary.append(i)

        # Non-cascading propagation over frozen primary trigger indices
        for i in primary:
            if cfg.attenuate_transition_bridges and seg[i - 1].internal_bridge_e > 0.0:
                _record_min(seg[i - 1].index, cfg.solid_flow_mult, "BRIDGE")
            _record_min(seg[i].index, cfg.solid_flow_mult, "PRIMARY")

            for offset in range(1, cfg.propagate_layers + 1):
                target_idx = i + offset
                if target_idx >= len(seg):
                    break
                if seg[target_idx].solid_infill_e < cfg.min_solid_e_mm:
                    break
                if cfg.enable_graduated_flow_decay:
                    mult = cfg.solid_flow_mult + (1.0 - cfg.solid_flow_mult) * (
                        offset / (cfg.propagate_layers + 1)
                    )
                else:
                    mult = cfg.solid_flow_mult
                _record_min(seg[target_idx].index, mult, "PROPAGATED")

        if cfg.preserve_top_backing_layer:
            for k in range(len(seg) - 1):
                next_top = seg[k + 1].top_surface_e
                cur_base = max(seg[k].solid_infill_e, seg[k].internal_bridge_e, 4.0)
                if (
                    next_top > 0.0
                    and next_top >= 0.25 * cur_base
                    and multipliers.pop(seg[k].index, None) is not None
                ):
                    reasons[seg[k].index] = "PROTECTED_TOP_BACKING"

    return multipliers, reasons


def compute_layer_flow_multipliers(
    stats: Sequence[LayerStats], cfg: HullGuardConfig
) -> dict[int, float]:
    """Compute per-layer internal solid-infill flow multipliers keyed by global index."""
    multipliers, _ = diagnose_layer_flow_multipliers(stats, cfg)
    return multipliers


def detect_transition_layers(stats: Sequence[LayerStats], cfg: HullGuardConfig) -> set[int]:
    """Identify global layer indices requiring internal solid-infill flow relief."""
    return set(compute_layer_flow_multipliers(stats, cfg).keys())
