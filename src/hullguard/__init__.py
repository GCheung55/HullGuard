"""HullGuard: OrcaSlicer post-processing plugin and CLI for Benchy hull-line mitigation."""

from hullguard.analyzer import analyze_stream, weighted_median
from hullguard.config import HullGuardConfig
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
    compute_smoothed_outer_feeds,
    detect_transition_layers,
    partition_z_segments,
)

__version__ = "0.0.3"

__all__ = [
    "ExtrusionMode",
    "HullGuardConfig",
    "LayerStats",
    "ParsedLine",
    "PipelineResult",
    "PipelineStatus",
    "RewriteCounters",
    "RewriteState",
    "__version__",
    "analyze_stream",
    "compute_layer_flow_multipliers",
    "compute_smoothed_outer_feeds",
    "detect_transition_layers",
    "parse_line",
    "partition_z_segments",
    "process_gcode_file",
    "rewrite_stream",
    "weighted_median",
]

try:
    from hullguard.orca_plugin import HullGuardCapability, HullGuardPlugin
except ImportError:  # pragma: no cover - headless CLI/test mode without OrcaSlicer host
    pass
else:
    __all__.extend(["HullGuardCapability", "HullGuardPlugin"])
