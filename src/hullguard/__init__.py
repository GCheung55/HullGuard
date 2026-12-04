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

__version__ = "0.0.1"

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
    "parse_line",
    "weighted_median",
]
