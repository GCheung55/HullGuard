"""HullGuard: OrcaSlicer post-processing plugin and CLI for Benchy hull-line mitigation."""

from hullguard._version import __version__
from hullguard.analyzer import analyze_stream
from hullguard.config import HullGuardConfig, migrate_config
from hullguard.config_ui import render_config_ui
from hullguard.inspector import (
    InspectionReport,
    LayerDiagnostic,
    format_inspection_report,
    inspect_gcode_file,
    read_3mf_settings,
)
from hullguard.models import (
    ExtrusionMode,
    LayerStats,
    PipelineResult,
    PipelineStatus,
    RewriteCounters,
    RewriteState,
)
from hullguard.parser import ParsedLine, parse_line
from hullguard.pipeline import process_gcode_file
from hullguard.rewriter import rewrite_stream
from hullguard.solver import (
    compute_layer_flow_multipliers,
    detect_transition_layers,
    diagnose_layer_flow_multipliers,
    partition_z_segments,
)

__all__ = [
    "ExtrusionMode",
    "HullGuardConfig",
    "InspectionReport",
    "LayerDiagnostic",
    "LayerStats",
    "ParsedLine",
    "PipelineResult",
    "PipelineStatus",
    "RewriteCounters",
    "RewriteState",
    "__version__",
    "analyze_stream",
    "compute_layer_flow_multipliers",
    "detect_transition_layers",
    "diagnose_layer_flow_multipliers",
    "format_inspection_report",
    "inspect_gcode_file",
    "migrate_config",
    "parse_line",
    "partition_z_segments",
    "process_gcode_file",
    "read_3mf_settings",
    "render_config_ui",
    "rewrite_stream",
]

try:
    from hullguard.orca_plugin import (
        HullGuardCapability as HullGuardCapability,
    )
    from hullguard.orca_plugin import (
        HullGuardPlugin as HullGuardPlugin,
    )
except ModuleNotFoundError as exc:  # pragma: no cover - headless mode without OrcaSlicer
    if exc.name not in ("orca", "orca.slicing"):
        raise
else:
    __all__.extend(["HullGuardCapability", "HullGuardPlugin"])
