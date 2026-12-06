"""Z-segment partitioning, sparse-to-solid transition detection, and Z-speed solver."""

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


def detect_transition_layers(
    stats: Sequence[LayerStats], cfg: HullGuardConfig
) -> set[int]:
    """Identify global layer indices requiring internal solid-infill flow relief."""
    flagged: set[int] = set()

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
                flagged.add(seg[i - 1].index)
            flagged.add(seg[i].index)
            for offset in range(1, cfg.propagate_layers + 1):
                target_idx = i + offset
                if target_idx >= len(seg):
                    break
                if seg[target_idx].solid_infill_e >= cfg.min_solid_e_mm:
                    flagged.add(seg[target_idx].index)
                else:
                    break

    return flagged


def _step_f(layer: LayerStats, ref_step_f: float) -> float:
    lh = (
        layer.layer_height
        if (layer.layer_height is not None and layer.layer_height > 0.0)
        else 0.2
    )
    return ref_step_f * (lh / 0.2)


def compute_smoothed_outer_feeds(
    stats: Sequence[LayerStats], cfg: HullGuardConfig
) -> list[float | None]:
    """Compute downward-only outer-wall feedrate caps (mm/min) aligned with `stats`."""
    if not cfg.enable_speed_smoothing:
        return [None] * len(stats)

    ref_step_f = cfg.max_z_speed_step_mm_s * 60.0
    min_f = cfg.min_outer_wall_speed_mm_s * 60.0
    result: list[float | None] = []

    for seg in partition_z_segments(stats):
        if len(seg) <= cfg.min_speed_anchor_layer:
            result.extend([None] * len(seg))
            continue

        # Floor-clamp before forward/backward sweeps so extreme overhangs do not
        # pull neighboring layers below min_f + step.
        work: list[float | None] = [
            max(layer.outer_wall_nominal_f, min_f)
            if layer.outer_wall_nominal_f is not None
            else None
            for layer in seg
        ]

        # Forward pass (bottom -> top), excluding layers below min_speed_anchor_layer
        last_val: float | None = None
        gap_step = 0.0
        for i in range(cfg.min_speed_anchor_layer, len(seg)):
            if last_val is not None:
                gap_step += _step_f(seg[i], ref_step_f)
            w = work[i]
            if w is not None:
                if last_val is not None:
                    w = min(w, last_val + gap_step)
                    work[i] = w
                last_val = w
                gap_step = 0.0

        # Backward pass (top -> bottom), bridging across None gaps symmetrically
        last_val = None
        gap_step = 0.0
        for i in range(len(seg) - 1, cfg.min_speed_anchor_layer - 1, -1):
            if last_val is not None:
                gap_step += _step_f(seg[i + 1], ref_step_f)
            w = work[i]
            if w is not None:
                if last_val is not None:
                    w = min(w, last_val + gap_step)
                    work[i] = w
                last_val = w
                gap_step = 0.0

        # No-self-cap projection: only emit a cap when smoothed envelope is strictly
        # below the layer's own nominal outer-wall feedrate.
        for i, layer in enumerate(seg):
            w = work[i]
            if (
                i >= cfg.min_speed_anchor_layer
                and w is not None
                and layer.outer_wall_nominal_f is not None
                and w < layer.outer_wall_nominal_f - 1.0
            ):
                result.append(w)
            else:
                result.append(None)

    return result
