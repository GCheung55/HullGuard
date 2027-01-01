"""Read-only G-code and .3mf diagnostic inspector for HullGuard."""

from __future__ import annotations

import json
import re
import zipfile
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from hullguard.analyzer import analyze_file_pass1
from hullguard.config import HullGuardConfig
from hullguard.solver import diagnose_layer_flow_multipliers

_RELEVANT_3MF_KEYS: tuple[str, ...] = (
    "layer_height",
    "infill_combination",
    "sparse_infill_density",
    "sparse_infill_pattern",
    "top_shell_layers",
    "bottom_shell_layers",
    "wall_loops",
    "internal_solid_infill_flow_ratio",
    "use_relative_e_distances",
    "gcode_flavor",
)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_MAX_3MF_SETTINGS_BYTES = 10 * 1024 * 1024  # 10 MiB


def _sanitize_terminal_text(value: object) -> str:
    """Escape C0, DEL, and C1 control characters before printing untrusted text to a terminal."""
    return _CONTROL_CHAR_RE.sub(lambda match: f"\\x{ord(match.group(0)):02x}", str(value))


@dataclass(frozen=True)
class LayerDiagnostic:
    """Per-layer diagnostic summary produced in read-only inspection mode."""

    index: int
    z_height: float | None
    sparse_infill_e: float
    bridge_e: float
    internal_bridge_e: float
    solid_infill_e: float
    top_surface_e: float
    flow_mult: float
    status: str
    estimated_e_delta: float


@dataclass(frozen=True)
class InspectionReport:
    """Structured diagnostic report returned by `inspect_gcode_file()`."""

    gcode_path: str
    status: str
    reason: str
    has_sentinel: bool
    line_ending: str
    layers_analyzed: int
    layers_flagged: tuple[int, ...]
    layers_protected: tuple[int, ...]
    estimated_total_e_delta: float
    layers: tuple[LayerDiagnostic, ...]
    project_settings: dict[str, Any]
    project_settings_warning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize report into a JSON-compatible dictionary."""
        return asdict(self)


def read_3mf_settings(path: Path | str) -> tuple[dict[str, Any], str | None]:
    """Extract relevant OrcaSlicer settings from a `.3mf` archive without modifying it."""
    archive_path = Path(path)
    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            target_name: str | None = None
            for name in zf.namelist():
                if name == "Metadata/project_settings.config":
                    target_name = name
                    break
            if target_name is None:
                for name in zf.namelist():
                    if name.casefold() == "metadata/project_settings.config":
                        target_name = name
                        break
            if target_name is None:
                return ({}, "Metadata/project_settings.config not found in .3mf archive")

            info = zf.getinfo(target_name)
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                return ({}, f"Unsupported or encrypted .3mf zip entry: {archive_path.name}")
            if info.file_size > _MAX_3MF_SETTINGS_BYTES:
                return (
                    {},
                    "Metadata/project_settings.config exceeds maximum allowed size "
                    f"({_MAX_3MF_SETTINGS_BYTES} bytes)",
                )

            try:
                with zf.open(info, "r") as member:
                    raw_bytes = member.read(_MAX_3MF_SETTINGS_BYTES + 1)
            except RuntimeError:
                return ({}, f"Unsupported or encrypted .3mf zip entry: {archive_path.name}")

            if len(raw_bytes) > _MAX_3MF_SETTINGS_BYTES:
                return (
                    {},
                    "Metadata/project_settings.config exceeds maximum allowed size "
                    f"({_MAX_3MF_SETTINGS_BYTES} bytes)",
                )
    except (zipfile.BadZipFile, zlib.error, EOFError):
        return ({}, f"Invalid or corrupted .3mf zip archive: {archive_path.name}")
    except NotImplementedError:
        return ({}, f"Unsupported or encrypted .3mf zip entry: {archive_path.name}")

    try:
        decoded = json.loads(raw_bytes.decode("utf-8-sig"))
    except RecursionError:
        return (
            {},
            "Unable to parse Metadata/project_settings.config: "
            "Malformed or excessively nested configuration JSON",
        )
    except ValueError as exc:
        return ({}, f"Unable to parse Metadata/project_settings.config: {exc}")

    if not isinstance(decoded, dict):
        return ({}, "Metadata/project_settings.config must contain a JSON object")

    extracted = {key: decoded[key] for key in _RELEVANT_3MF_KEYS if key in decoded}
    return (extracted, None)


def inspect_gcode_file(
    path: Path | str,
    cfg: HullGuardConfig,
    *,
    threemf_path: Path | str | None = None,
) -> InspectionReport:
    """Analyze a G-code file (and optional `.3mf`) without modifying any file on disk."""
    src_path = Path(path)
    project_settings: dict[str, Any] = {}
    project_settings_warning: str | None = None
    if threemf_path is not None:
        project_settings, project_settings_warning = read_3mf_settings(threemf_path)

    analysis = analyze_file_pass1(src_path, cfg, stop_on_sentinel=False)
    has_sentinel = analysis.has_sentinel
    line_ending_label = "CRLF" if analysis.line_ending == "\r\n" else "LF"

    def _skipped_report(reason: str) -> InspectionReport:
        return InspectionReport(
            gcode_path=str(src_path),
            status="skipped",
            reason=reason,
            has_sentinel=has_sentinel,
            line_ending=line_ending_label,
            layers_analyzed=0,
            layers_flagged=(),
            layers_protected=(),
            estimated_total_e_delta=0.0,
            layers=(),
            project_settings=project_settings,
            project_settings_warning=project_settings_warning,
        )

    if analysis.skip_reason is not None:
        return _skipped_report(analysis.skip_reason)

    stats = analysis.stats

    if len(stats) == 0:
        return _skipped_report("No layer markers found")

    multipliers, reasons = diagnose_layer_flow_multipliers(stats, cfg)
    if has_sentinel or not cfg.enabled or cfg.solid_flow_mult >= 1.0:
        effective_mults: dict[int, float] = {}
        effective_reasons: dict[int, str] = {}
    else:
        effective_mults = multipliers
        effective_reasons = reasons

    target_solid_set = {t.casefold() for t in cfg.target_solid_types}
    include_internal_bridge = cfg.attenuates_internal_bridge() and (
        "internal bridge" not in target_solid_set
    )

    layer_rows: list[LayerDiagnostic] = []
    flagged_indices: list[int] = []
    protected_indices: list[int] = []
    total_delta = 0.0

    for layer in stats:
        flow_mult = effective_mults.get(layer.index, 1.0)
        layer_status = effective_reasons.get(layer.index, "-")
        if flow_mult < 1.0:
            target_e = layer.solid_infill_e + (
                layer.internal_bridge_e if include_internal_bridge else 0.0
            )
            est_delta = -(target_e * (1.0 - flow_mult))
            flagged_indices.append(layer.index)
            total_delta += est_delta
        else:
            est_delta = 0.0

        if layer_status == "PROTECTED_TOP_BACKING":
            protected_indices.append(layer.index)

        layer_rows.append(
            LayerDiagnostic(
                index=layer.index,
                z_height=layer.z_height,
                sparse_infill_e=layer.sparse_infill_e,
                bridge_e=layer.bridge_e,
                internal_bridge_e=layer.internal_bridge_e,
                solid_infill_e=layer.solid_infill_e,
                top_surface_e=layer.top_surface_e,
                flow_mult=flow_mult,
                status=layer_status,
                estimated_e_delta=est_delta,
            )
        )

    if has_sentinel:
        status = "already_processed"
        reason = "Already processed by HullGuard"
    elif not cfg.enabled:
        status = "skipped"
        reason = "HullGuard disabled in configuration"
    elif cfg.solid_flow_mult >= 1.0:
        status = "skipped"
        reason = "Flow multiplier is 1.0 (no attenuation)"
    elif len(flagged_indices) == 0:
        status = "skipped"
        reason = "No transition layers required"
    else:
        status = "ready"
        reason = "Ready to apply HullGuard mitigations"

    return InspectionReport(
        gcode_path=str(src_path),
        status=status,
        reason=reason,
        has_sentinel=has_sentinel,
        line_ending=line_ending_label,
        layers_analyzed=len(stats),
        layers_flagged=tuple(flagged_indices),
        layers_protected=tuple(protected_indices),
        estimated_total_e_delta=total_delta,
        layers=tuple(layer_rows),
        project_settings=project_settings,
        project_settings_warning=project_settings_warning,
    )


def format_inspection_report(report: InspectionReport, *, all_layers: bool = False) -> str:
    """Format an `InspectionReport` into a human-readable diagnostic summary and table."""
    lines = [
        f"File: {_sanitize_terminal_text(report.gcode_path)}",
        f"Status: {report.status} ({report.reason})",
        (
            f"Sentinel: {'present' if report.has_sentinel else 'absent'} | "
            f"Line endings: {report.line_ending} | "
            f"Layers analyzed: {report.layers_analyzed}"
        ),
        (
            f"Flagged layers ({len(report.layers_flagged)}): {list(report.layers_flagged)} | "
            f"Protected backing ({len(report.layers_protected)}): "
            f"{list(report.layers_protected)} | "
            f"Estimated E delta: {report.estimated_total_e_delta:+.3f} mm"
        ),
    ]

    if report.project_settings_warning is not None:
        lines.append(f".3mf warning: {_sanitize_terminal_text(report.project_settings_warning)}")
    elif report.project_settings:
        pairs = ", ".join(
            f"{_sanitize_terminal_text(k)}={_sanitize_terminal_text(v)}"
            for k, v in report.project_settings.items()
        )
        lines.append(f".3mf settings: {pairs}")

    if not report.layers:
        return "\n".join(lines)

    if all_layers:
        selected_indices = list(range(len(report.layers)))
    else:
        notable = {idx for idx, row in enumerate(report.layers) if row.status != "-"}
        if not notable:
            lines.append("Layers: (no transition layers detected; use --all-layers to show all)")
            return "\n".join(lines)
        expanded: set[int] = set()
        for idx in notable:
            expanded.add(idx)
            if idx - 1 >= 0:
                expanded.add(idx - 1)
            if idx + 1 < len(report.layers):
                expanded.add(idx + 1)
        selected_indices = sorted(expanded)

    header = (
        f"{'Layer':>5}  {'Z(mm)':>7}  {'SparseE':>8}  {'IntBrgE':>8}  "
        f"{'SolidE':>8}  {'TopE':>8}  {'Mult':>6}  Status"
    )
    lines.append("")
    lines.append(header)
    lines.append("-" * len(header))

    prev_idx: int | None = None
    if selected_indices[0] > 0:
        lines.append("  ...")
    for pos in selected_indices:
        if prev_idx is not None and pos > prev_idx + 1:
            lines.append("  ...")
        row = report.layers[pos]
        z_str = f"{row.z_height:.2f}" if row.z_height is not None else "   n/a"
        lines.append(
            f"{row.index:>5}  {z_str:>7}  {row.sparse_infill_e:>8.2f}  "
            f"{row.internal_bridge_e:>8.2f}  {row.solid_infill_e:>8.2f}  "
            f"{row.top_surface_e:>8.2f}  {row.flow_mult:>6.3f}  {row.status}"
        )
        prev_idx = pos
    if selected_indices[-1] < len(report.layers) - 1:
        lines.append("  ...")

    return "\n".join(lines)
