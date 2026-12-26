"""Standalone headless CLI and post-processing script entrypoint for HullGuard."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from hullguard._version import __version__
from hullguard.config import HullGuardConfig, migrate_config
from hullguard.inspector import format_inspection_report, inspect_gcode_file
from hullguard.models import PipelineStatus
from hullguard.pipeline import process_gcode_file


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for `hullguard`."""
    parser = argparse.ArgumentParser(
        prog="hullguard",
        description="Post-process OrcaSlicer G-code to mitigate the Benchy hull line.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "gcode_path",
        nargs="?",
        default=None,
        help="Input G-code path for in-place processing (post-processing script mode).",
    )
    parser.add_argument(
        "--in",
        dest="input_path",
        default=None,
        help="Input G-code file path.",
    )
    parser.add_argument(
        "--out",
        dest="output_path",
        default=None,
        help="Output G-code file path (requires --in).",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Modify --in file atomically in place.",
    )
    parser.add_argument(
        "--config",
        dest="config_path",
        default=None,
        help="Optional JSON configuration file overriding HullGuardConfig defaults.",
    )
    parser.add_argument(
        "--solid-flow-mult",
        type=float,
        default=None,
        help="Override solid_flow_mult multiplier [0.75, 1.00].",
    )
    parser.add_argument(
        "--verify-idempotent",
        action="store_true",
        help="Re-run HullGuard on the output and verify SKIPPED + byte-for-byte identity.",
    )
    parser.add_argument(
        "--inspect",
        action="store_true",
        help="Analyze input G-code (and optional --3mf) without modifying any file.",
    )
    parser.add_argument(
        "--3mf",
        dest="threemf_path",
        default=None,
        help="Optional OrcaSlicer .3mf archive to include slicer settings in --inspect output.",
    )
    parser.add_argument(
        "--all-layers",
        action="store_true",
        help="Include every layer in --inspect output (not just transition neighborhoods).",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit machine-readable JSON for --inspect mode.",
    )
    return parser


def _resolve_io_paths(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> tuple[Path, Path | None]:
    if args.inspect:
        if args.output_path is not None or args.in_place or args.verify_idempotent:
            parser.error(
                "--inspect is read-only and cannot be combined with "
                "--out, --in-place, or --verify-idempotent"
            )
        if args.gcode_path is not None and args.input_path is not None:
            parser.error("Provide either positional gcode_path or --in <input.gcode>, not both")
        if args.gcode_path is not None:
            return Path(args.gcode_path), None
        if args.input_path is not None:
            return Path(args.input_path), None
        parser.error("Provide either positional gcode_path or --in <input.gcode> with --inspect")

    if args.threemf_path is not None or args.all_layers or args.as_json:
        parser.error("--3mf, --all-layers, and --json require --inspect")

    if args.gcode_path is not None:
        if args.input_path is not None or args.output_path is not None or args.in_place:
            parser.error("Positional gcode_path cannot be combined with --in, --out, or --in-place")
        return Path(args.gcode_path), None

    if args.input_path is None:
        parser.error("Provide either positional gcode_path or --in <input.gcode>")

    has_out = args.output_path is not None
    if has_out == args.in_place:
        parser.error("Specify exactly one of --out <output.gcode> or --in-place with --in")

    return Path(args.input_path), (Path(args.output_path) if has_out else None)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning process exit code (0=ok, 1=runtime error, 2=CLI error)."""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
        in_path, out_path = _resolve_io_paths(parser, args)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 2)

    try:
        raw_cfg: dict[str, Any] = {}
        removed_keys: list[str] = []
        folded_disabled = False
        if args.config_path is not None:
            try:
                parsed_json = json.loads(Path(args.config_path).read_text(encoding="utf-8-sig"))
            except RecursionError as exc:
                raise ValueError("Malformed or excessively nested configuration JSON") from exc
            if not isinstance(parsed_json, dict):
                raise ValueError("Configuration JSON file must contain a top-level object")
            folded_disabled = (
                parsed_json.get("enable_flow_attenuation") is False
                and parsed_json.get("enabled") is not False
            )
            migrated_cfg, removed_keys = migrate_config(parsed_json)
            raw_cfg.update(migrated_cfg)

        if args.solid_flow_mult is not None:
            raw_cfg["solid_flow_mult"] = args.solid_flow_mult

        cfg = HullGuardConfig.from_mapping(raw_cfg)
        if removed_keys:
            note = "hullguard deprecation notice: ignored deprecated config key(s): " + ", ".join(
                removed_keys
            )
            if folded_disabled:
                note += " (folded enable_flow_attenuation=false -> enabled=false)"
            print(note, file=sys.stderr)
        if args.inspect:
            report = inspect_gcode_file(in_path, cfg, threemf_path=args.threemf_path)
            if args.as_json:
                print(json.dumps(report.to_dict(), indent=2))
            else:
                print(format_inspection_report(report, all_layers=args.all_layers))
            return 0

        result = process_gcode_file(in_path, cfg, output_path=out_path)

        if args.verify_idempotent:
            verify_target = out_path if out_path is not None else in_path
            before = verify_target.read_bytes()
            second = process_gcode_file(verify_target, cfg)
            after = verify_target.read_bytes()
            if second.status is not PipelineStatus.SKIPPED or before != after:
                print(
                    f"Idempotency verification failed: second run returned {second.status.value}",
                    file=sys.stderr,
                )
                return 1

        print(
            f"hullguard: {result.status.value} ({result.reason}) "
            f"layers={result.layers_analyzed} flagged={list(result.layers_flagged)} "
            f"scaled={result.moves_flow_scaled} "
            f"g92={result.g92_resyncs_emitted}"
        )
        return 0
    except (ValueError, UnicodeDecodeError, OSError) as exc:
        print(f"hullguard error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
