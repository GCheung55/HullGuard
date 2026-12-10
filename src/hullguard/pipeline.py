"""End-to-end streaming file pipeline and atomic I/O for HullGuard."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from hullguard.analyzer import analyze_stream
from hullguard.config import HullGuardConfig
from hullguard.models import PipelineResult, PipelineStatus, RewriteCounters
from hullguard.parser import is_thumbnail_end_line, is_thumbnail_start_line, parse_line
from hullguard.rewriter import rewrite_stream
from hullguard.solver import compute_layer_flow_multipliers, compute_smoothed_outer_feeds

_CHUNK_BYTES = 1024 * 1024


def _copy_verbatim_atomic(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    replaced = False
    try:
        with tempfile.NamedTemporaryFile(
            dir=dst.parent,
            prefix=".hullguard_",
            suffix=".tmp",
            delete=False,
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            with src.open("rb") as src_fh:
                shutil.copyfileobj(src_fh, tmp_fh, length=_CHUNK_BYTES)
        os.replace(tmp_path, dst)
        replaced = True
    finally:
        if not replaced and tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _preflight_header(path: Path) -> tuple[bool, str]:
    line_ending: str | None = None
    in_thumbnail = False

    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        for raw_line in fh:
            if line_ending is None:
                if raw_line.endswith("\r\n"):
                    line_ending = "\r\n"
                elif raw_line.endswith("\n"):
                    line_ending = "\n"

            if in_thumbnail:
                if is_thumbnail_end_line(raw_line):
                    in_thumbnail = False
                continue
            if is_thumbnail_start_line(raw_line):
                in_thumbnail = True
                continue

            parsed = parse_line(raw_line)
            if parsed.is_sentinel:
                return (True, line_ending or "\n")
            if parsed.is_layer_change:
                break

    return (False, line_ending or "\n")


def process_gcode_file(
    path: Path | str,
    cfg: HullGuardConfig,
    output_path: Path | str | None = None,
) -> PipelineResult:
    """Run HullGuard's two-pass streaming pipeline on a G-code file."""
    import hullguard

    src_path = Path(path)
    dst_path = Path(output_path) if output_path is not None else src_path
    is_in_place = (output_path is None) or (dst_path.resolve() == src_path.resolve())

    def _finish_skip(reason: str, layers_analyzed: int = 0) -> PipelineResult:
        if not is_in_place:
            _copy_verbatim_atomic(src_path, dst_path)
        return PipelineResult(
            status=PipelineStatus.SKIPPED,
            reason=reason,
            layers_analyzed=layers_analyzed,
        )

    if not cfg.enabled:
        return _finish_skip("HullGuard disabled in configuration")

    with src_path.open("rb") as bin_fh:
        header_bytes = bin_fh.read(4)
    if header_bytes.startswith(b"GCDE") or b"\x00" in header_bytes:
        return _finish_skip("Binary G-code (.bgcode) is unsupported")

    has_sentinel, line_ending = _preflight_header(src_path)
    if has_sentinel:
        return _finish_skip("Already processed by HullGuard")

    with src_path.open("r", encoding="utf-8-sig", newline="") as src_fh:
        stats, skip_reason = analyze_stream(src_fh, cfg)

    if skip_reason is not None:
        return _finish_skip(skip_reason)
    if len(stats) == 0:
        return _finish_skip("No layer markers found")

    layer_flow_mults = compute_layer_flow_multipliers(stats, cfg)
    speed_caps = compute_smoothed_outer_feeds(stats, cfg)

    flow_active = (
        cfg.enable_flow_attenuation
        and cfg.solid_flow_mult < 1.0
        and len(layer_flow_mults) > 0
    )
    speed_active = any(cap is not None for cap in speed_caps)
    if not flow_active and not speed_active:
        return _finish_skip(
            "No transition layers or speed caps required",
            layers_analyzed=len(stats),
        )

    effective_mults = layer_flow_mults if flow_active else {}
    counters = RewriteCounters()

    if not is_in_place:
        dst_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_path: Path | None = None
    replaced = False
    try:
        with tempfile.NamedTemporaryFile(
            dir=dst_path.parent,
            prefix=".hullguard_",
            suffix=".tmp",
            delete=False,
            mode="w",
            encoding="utf-8",
            newline="",
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            with src_path.open("r", encoding="utf-8-sig", newline="") as src_fh:
                for out_line in rewrite_stream(
                    src_fh,
                    stats,
                    effective_mults,
                    speed_caps,
                    cfg,
                    version=hullguard.__version__,
                    line_ending=line_ending,
                    counters=counters,
                ):
                    tmp_fh.write(out_line)
        os.replace(tmp_path, dst_path)
        replaced = True
    finally:
        if not replaced and tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    return PipelineResult(
        status=PipelineStatus.APPLIED,
        reason="Applied HullGuard mitigations",
        layers_analyzed=len(stats),
        layers_flagged=tuple(sorted(effective_mults)),
        moves_flow_scaled=counters.moves_flow_scaled,
        moves_speed_capped=counters.moves_speed_capped,
        g92_resyncs_emitted=counters.g92_resyncs_emitted,
    )
