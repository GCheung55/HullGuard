"""HullGuard: OrcaSlicer post-processing plugin and CLI for Benchy hull-line mitigation."""

from hullguard.config import HullGuardConfig
from hullguard.models import (
    ExtrusionMode,
    LayerStats,
    PipelineResult,
    PipelineStatus,
    RewriteCounters,
    RewriteState,
)

__version__ = "0.0.1"

__all__ = [
    "ExtrusionMode",
    "HullGuardConfig",
    "LayerStats",
    "PipelineResult",
    "PipelineStatus",
    "RewriteCounters",
    "RewriteState",
    "__version__",
]
