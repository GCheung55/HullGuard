"""OrcaSlicer 2.5.0-dev+ plugin adapter for HullGuard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import orca

from hullguard.config import HullGuardConfig, migrate_config
from hullguard.config_ui import render_config_ui
from hullguard.models import PipelineStatus
from hullguard.pipeline import process_gcode_file


class HullGuardCapability(orca.slicing.SlicingPipelineCapabilityBase):
    """Slicing pipeline capability executing HullGuard at `psGCodePostProcess`."""

    def get_name(self) -> str:
        """Return manifest-safe capability name (must omit ';')."""
        return "HullGuard - Post Processor"

    def get_default_config(self) -> dict[str, Any]:
        """Return JSON-serializable default configuration dictionary."""
        return HullGuardConfig().to_dict()

    def has_config_ui(self) -> bool:
        """Declare that HullGuard provides a custom HTML configuration UI."""
        return True

    def get_config_ui(self) -> str:
        """Return the self-contained HTML string for OrcaSlicer's config WebView."""
        return render_config_ui()

    def _load_config(self) -> HullGuardConfig:
        raw = self.get_config()
        if raw is None:
            raw_str = "{}"
        elif isinstance(raw, str):
            raw_str = raw.strip() or "{}"
        else:
            raise ValueError(f"Plugin config must be a JSON string, got {type(raw).__name__}")

        try:
            decoded = json.loads(raw_str)
        except RecursionError as exc:
            raise ValueError("Malformed or excessively nested configuration JSON") from exc
        if not isinstance(decoded, dict):
            raise ValueError("Plugin configuration JSON must be an object")

        migrated, _ = migrate_config(decoded)
        return HullGuardConfig.from_mapping(migrated)

    def execute(self, ctx: orca.slicing.SlicingPipelineContext) -> orca.ExecutionResult:
        """Execute HullGuard on `ctx.gcode_path` during `psGCodePostProcess`."""
        if ctx.step != orca.slicing.Step.psGCodePostProcess:
            return orca.ExecutionResult.success("")

        try:
            cfg = self._load_config()
            gcode_path = getattr(ctx, "gcode_path", None)
            if not isinstance(gcode_path, (str, Path)) or not str(gcode_path):
                raise ValueError("Missing or invalid ctx.gcode_path")

            res = process_gcode_file(Path(gcode_path), cfg)
            if res.status is PipelineStatus.SKIPPED:
                return orca.ExecutionResult.skipped(res.reason)

            return orca.ExecutionResult.success(
                f"HullGuard applied: layers={res.layers_analyzed}, "
                f"flagged={list(res.layers_flagged)}, "
                f"scaled={res.moves_flow_scaled}, "
                f"g92={res.g92_resyncs_emitted}"
            )
        except (ValueError, UnicodeDecodeError, OSError) as exc:
            return orca.ExecutionResult.failure(
                orca.PluginResult.RecoverableError,
                f"HullGuard recoverable error: {exc}",
            )


@orca.plugin
class HullGuardPlugin(orca.base):
    """OrcaSlicer plugin entrypoint registering `HullGuardCapability`."""

    def register_capabilities(self) -> None:
        orca.register_capability(HullGuardCapability)
