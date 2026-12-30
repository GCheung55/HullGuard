"""Hatchling custom build hook to compile the Config UI via Vite."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface[Any]):
    """Build `src/hullguard/assets/config_ui.html` from `ui/` before packaging."""

    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        """Run the Vite UI build for `sdist` and `wheel` targets when required."""
        del build_data
        if version == "editable" or self.target_name not in {"sdist", "wheel"}:
            return

        root = Path(self.root)
        ui_dir = root / "ui"
        html_path = root / "src" / "hullguard" / "assets" / "config_ui.html"
        node_modules = ui_dir / "node_modules"

        skip_requested = os.environ.get("HULLGUARD_SKIP_UI_BUILD") == "1"
        wheel_from_sdist = self.target_name == "wheel" and not node_modules.is_dir()
        if html_path.is_file() and (skip_requested or wheel_from_sdist):
            return

        if not node_modules.is_dir():
            raise RuntimeError(
                f"UI dependencies are missing ({node_modules} not found). "
                "Run `python scripts/dev.py ui-install` or `npm --prefix ui ci` first."
            )

        npm_bin = shutil.which("npm")
        if npm_bin is None and os.name == "nt":
            npm_bin = shutil.which("npm.cmd")
        if npm_bin is None:
            raise RuntimeError(
                "Node.js >=22 / `npm` is required to build the Config UI "
                "(`src/hullguard/assets/config_ui.html`)."
            )

        subprocess.run(
            [npm_bin, "--prefix", str(ui_dir), "run", "build"],
            cwd=root,
            check=True,
        )
