"""Open HullGuard's offline custom HTML configuration UI in a local browser (Issue #4)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = str(REPO_ROOT / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from hullguard.config_ui import (  # noqa: E402
    _escape_json_for_script,
    _read_bundled_template,
    render_config_ui,
)


def _ensure_ui_built_via_dev_script() -> bool:
    """Load `scripts/dev.py` directly (works even when `scripts/` is not on `sys.path`)."""
    dev_script = REPO_ROOT / "scripts" / "dev.py"
    spec = importlib.util.spec_from_file_location("hullguard_dev_helper", dev_script)
    if spec is None or spec.loader is None:
        return False
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return bool(mod.ensure_ui_built(REPO_ROOT))


def load_preview_config(raw_arg: str) -> dict[str, Any]:
    """Load preview configuration from a JSON file path or inline JSON object string."""
    candidate = Path(raw_arg)
    is_file = False
    if not raw_arg.lstrip().startswith("{"):
        try:
            is_file = candidate.is_file()
        except OSError:
            is_file = False

    if is_file:
        text = candidate.read_text(encoding="utf-8-sig")
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in config file {candidate}: {exc}") from exc
    else:
        try:
            decoded = json.loads(raw_arg)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"--config value {raw_arg!r} is neither an existing file nor valid JSON: {exc}"
            ) from exc

    if not isinstance(decoded, dict):
        raise ValueError("Preview --config JSON must be a top-level object")
    return decoded


def build_preview_html(
    *,
    config_data: dict[str, Any] | None = None,
    scope: str = "global",
    read_only: bool = False,
    has_preset_override: bool = False,
    theme: str | None = None,
) -> str:
    """Render the config UI HTML with optional pre-seeded mock state and theme override."""
    if _ensure_ui_built_via_dev_script():
        _read_bundled_template.cache_clear()
    html = render_config_ui()

    if theme in ("light", "dark"):
        target_tag = '<html lang="en">'
        if target_tag not in html:
            raise RuntimeError("Config UI template missing expected <html> root tag")
        html = html.replace(target_tag, f'<html lang="en" data-orca-theme="{theme}">', 1)

    statements: list[str] = []
    if config_data is not None:
        escaped_cfg = _escape_json_for_script(json.dumps(config_data, ensure_ascii=True))
        statements.append(f"window.__HULLGUARD_PREVIEW_CONFIG__ = {escaped_cfg};")

    if scope != "global" or read_only or has_preset_override:
        ctx = {
            "scope": scope,
            "readOnly": bool(read_only),
            "hasPresetOverride": bool(has_preset_override),
        }
        escaped_ctx = _escape_json_for_script(json.dumps(ctx, ensure_ascii=True))
        statements.append(f"window.__HULLGUARD_PREVIEW_CONTEXT__ = {escaped_ctx};")

    if statements:
        head_close = "</head>"
        if head_close not in html:
            raise RuntimeError("Config UI template missing </head> closing tag")
        bootstrap = "<script>\n" + "\n".join(statements) + "\n</script>\n"
        html = html.replace(head_close, bootstrap + head_close, 1)

    return html


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for `scripts/preview_config_ui.py`."""
    parser = argparse.ArgumentParser(
        prog="scripts/preview_config_ui.py",
        description="Render HullGuard's custom HTML config UI and open it in a browser.",
    )
    parser.add_argument(
        "--config",
        dest="config_spec",
        default=None,
        help=(
            "Optional JSON file path or inline JSON object to pre-seed "
            "mock window.orca.getConfig()."
        ),
    )
    parser.add_argument(
        "--scope",
        choices=("global", "preset"),
        default="global",
        help="Mock dialog scope for window.orca.getContext() (default: global).",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Simulate a read-only system preset context.",
    )
    parser.add_argument(
        "--has-preset-override",
        action="store_true",
        help="Simulate an editable preset with active overrides (when --scope preset).",
    )
    parser.add_argument(
        "--theme",
        choices=("light", "dark"),
        default=None,
        help="Optional initial theme override (default follows OS color scheme).",
    )
    parser.add_argument(
        "--out",
        dest="out_path",
        default=None,
        help="Optional destination HTML path (default creates a temporary .html file).",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Write the HTML preview file and print its path without opening a browser.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint rendering the standalone config UI preview."""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 2)

    try:
        config_data = (
            load_preview_config(args.config_spec) if args.config_spec is not None else None
        )
        html = build_preview_html(
            config_data=config_data,
            scope=args.scope,
            read_only=args.read_only,
            has_preset_override=args.has_preset_override,
            theme=args.theme,
        )

        if args.out_path is not None:
            out_path = Path(args.out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(html, encoding="utf-8")
        else:
            with tempfile.NamedTemporaryFile(
                prefix="hullguard_config_ui_",
                suffix=".html",
                mode="w",
                encoding="utf-8",
                delete=False,
            ) as fh:
                fh.write(html)
                out_path = Path(fh.name)

        print(str(out_path))
        if not args.no_open:
            webbrowser.open(out_path.resolve().as_uri())
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"preview_config_ui error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
