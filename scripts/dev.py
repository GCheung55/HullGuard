"""Cross-platform local development workflow for HullGuard (Issue #2)."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_PYPROJECT_VERSION_RE = re.compile(r'^(version\s*=\s*)"[^"]+"', re.MULTILINE)
_INIT_VERSION_RE = re.compile(r'^(__version__\s*=\s*)"[^"]+"', re.MULTILINE)


def resolve_python(repo_root: Path = REPO_ROOT) -> Path:
    """Return the repo virtualenv Python interpreter if present, else `sys.executable`."""
    candidates = (
        repo_root / ".venv" / "Scripts" / "python.exe",
        repo_root / ".venv" / "bin" / "python",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return Path(sys.executable)


def read_current_version(repo_root: Path = REPO_ROOT) -> str:
    """Read `[project].version` from `pyproject.toml`."""
    pyproject_path = repo_root / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    version = data.get("project", {}).get("version")
    if not isinstance(version, str) or not version:
        raise ValueError(f"Missing [project].version in {pyproject_path}")
    return version


def bump_version(
    new_version: str, *, repo_root: Path = REPO_ROOT
) -> tuple[str, str]:
    """Validate semver `X.Y.Z` and update `pyproject.toml` and `__init__.py` atomically."""
    if not _SEMVER_RE.fullmatch(new_version):
        raise ValueError(
            f"Version must follow MAJOR.MINOR.PATCH (e.g. 0.0.4), got {new_version!r}"
        )

    pyproject_path = repo_root / "pyproject.toml"
    init_path = repo_root / "src" / "hullguard" / "__init__.py"

    old_version = read_current_version(repo_root)
    pyproject_text = pyproject_path.read_text(encoding="utf-8")
    init_text = init_path.read_text(encoding="utf-8")

    updated_pyproject, py_count = _PYPROJECT_VERSION_RE.subn(
        rf'\1"{new_version}"', pyproject_text, count=1
    )
    updated_init, init_count = _INIT_VERSION_RE.subn(
        rf'\1"{new_version}"', init_text, count=1
    )

    if py_count != 1:
        raise ValueError(f"Could not locate version field in {pyproject_path}")
    if init_count != 1:
        raise ValueError(f"Could not locate __version__ field in {init_path}")

    pyproject_path.write_text(updated_pyproject, encoding="utf-8")
    init_path.write_text(updated_init, encoding="utf-8")
    return (old_version, new_version)


def build_wheel(*, repo_root: Path = REPO_ROOT, offline: bool = True) -> Path:
    """Build the pure-Python wheel into `dist/` and return its path."""
    uv_bin = shutil.which("uv")
    if uv_bin is not None:
        cmd = [uv_bin, "build", "--wheel"]
        if offline:
            cmd.append("--offline")
    else:
        py = resolve_python(repo_root)
        cmd = [str(py), "-m", "build", "--wheel", "--no-isolation"]

    subprocess.run(cmd, cwd=repo_root, check=True)

    version = read_current_version(repo_root)
    wheel_path = repo_root / "dist" / f"hullguard-{version}-py3-none-any.whl"
    if not wheel_path.is_file():
        raise FileNotFoundError(f"Expected built wheel not found: {wheel_path}")
    return wheel_path


def run_tests(*, repo_root: Path = REPO_ROOT) -> None:
    """Run pytest and the CLI `--verify-idempotent` smoke test."""
    py = resolve_python(repo_root)
    subprocess.run([str(py), "-m", "pytest", "-q", "tests/"], cwd=repo_root, check=True)

    fixture = repo_root / "tests" / "fixtures" / "benchy_klipper.gcode"
    env = os.environ.copy()
    src_str = str(repo_root / "src")
    existing_pp = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        f"{src_str}{os.pathsep}{existing_pp}" if existing_pp else src_str
    )

    with tempfile.TemporaryDirectory(prefix="hullguard_smoke_") as tmp_dir:
        out_gcode = Path(tmp_dir) / "benchy_klipper_out.gcode"
        subprocess.run(
            [
                str(py),
                "-m",
                "hullguard.cli",
                "--in",
                str(fixture),
                "--out",
                str(out_gcode),
                "--verify-idempotent",
            ],
            cwd=repo_root,
            env=env,
            check=True,
        )


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for `scripts/dev.py`."""
    parser = argparse.ArgumentParser(
        prog="scripts/dev.py",
        description="Local development helper for testing, building, and bumping HullGuard.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("test", help="Run pytest and CLI idempotency smoke test.")

    build_p = sub.add_parser("build", help="Build pure-Python wheel into dist/.")
    build_p.add_argument(
        "--online",
        action="store_true",
        help="Allow network access instead of `uv build --wheel --offline`.",
    )

    bump_p = sub.add_parser(
        "bump", help="Bump semver across pyproject.toml and src/hullguard/__init__.py."
    )
    bump_p.add_argument("version", help="New MAJOR.MINOR.PATCH version string.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `scripts/dev.py`."""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 2)

    try:
        if args.command == "test":
            run_tests()
            return 0
        if args.command == "build":
            wheel = build_wheel(offline=not args.online)
            print(f"Built wheel: {wheel}")
            return 0
        if args.command == "bump":
            old_ver, new_ver = bump_version(args.version)
            print(f"Bumped version: {old_ver} -> {new_ver}")
            return 0
    except (ValueError, FileNotFoundError, OSError, subprocess.CalledProcessError) as exc:
        print(f"dev.py error: {exc}", file=sys.stderr)
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
