"""Cross-platform local development workflow for HullGuard."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_VERSION_RE = re.compile(r'^(__version__\s*=\s*)"([^"]+)"', re.MULTILINE)
_WHEEL_VERSION_RE = re.compile(r"^hullguard-(\d+\.\d+\.\d+)-")
_README_WHEEL_RE = re.compile(r"dist/hullguard-\d+\.\d+\.\d+-py3-none-any\.whl")
_SECURITY_SUPPORTED_RE = re.compile(r"^(\|\s*`)\d+\.\d+\.\d+(`\s*/\s*`main`\s*\|)", re.MULTILINE)
_SECURITY_UNSUPPORTED_RE = re.compile(r"^(\|\s*`<\s*)\d+\.\d+\.\d+(`\s*\|)", re.MULTILINE)
_FENCED_CODE_RE = re.compile(r"(```.*?```|~~~.*?~~~)", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"(``.*?``|`[^`\n]*`)")
_MD_LINK_RE = re.compile(r"(!?)\[([^\[\]]*)\]\(([^)]+)\)")
_MD_BADGE_LINK_RE = re.compile(r"\[!\[[^\[\]]*\]\([^)]+\)\]\(([^)]+)\)")
_HTML_SRC_RE = re.compile(
    r"""\b(src|srcset)\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
_ROOT_DOC_NAMES = (
    "README.md",
    "CONTRIBUTING.md",
    "RELEASE.md",
    "SECURITY.md",
    "CHANGELOG.md",
)
_IGNORED_SCHEMES = ("http://", "https://", "mailto:", "tel:", "data:", "javascript:")
_UI_HASH_STATIC_FILES = (
    "ui/index.html",
    "ui/vite.config.ts",
    "ui/tsconfig.json",
    "ui/package.json",
    "ui/package-lock.json",
)
_UI_BUILD_STAMP_REL = Path("ui/dist/.build-input.sha256")
_UI_ASSET_HTML_REL = Path("src/hullguard/assets/config_ui.html")


def _venv_python(venv_dir: Path) -> Path | None:
    """Return the Python interpreter inside `venv_dir` if present."""
    for candidate in (
        venv_dir / "Scripts" / "python.exe",
        venv_dir / "bin" / "python",
    ):
        if candidate.is_file():
            return candidate
    return None


def resolve_python(repo_root: Path = REPO_ROOT) -> Path:
    """Return local or main-worktree `.venv` Python if present, else `sys.executable`."""
    local_py = _venv_python(repo_root / ".venv")
    if local_py is not None:
        return local_py

    git_bin = shutil.which("git")
    if git_bin is not None and repo_root.is_dir():
        proc = subprocess.run(
            [git_bin, "rev-parse", "--git-common-dir"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        raw_common = proc.stdout.strip()
        if proc.returncode == 0 and raw_common:
            common_dir = Path(raw_common)
            if not common_dir.is_absolute():
                common_dir = (repo_root / common_dir).resolve()
            else:
                common_dir = common_dir.resolve()
            if common_dir.name == ".git":
                main_py = _venv_python(common_dir.parent / ".venv")
                if main_py is not None:
                    return main_py

    return Path(sys.executable)


def _src_pythonpath_env(repo_root: Path) -> dict[str, str]:
    """Return environment copy with `<repo_root>/src` prepended to `PYTHONPATH`."""
    env = os.environ.copy()
    src_str = str(repo_root / "src")
    existing_pp = env.get("PYTHONPATH")
    env["PYTHONPATH"] = f"{src_str}{os.pathsep}{existing_pp}" if existing_pp else src_str
    return env


def read_current_version(repo_root: Path = REPO_ROOT) -> str:
    """Read `__version__` from `src/hullguard/_version.py`."""
    version_path = repo_root / "src" / "hullguard" / "_version.py"
    text = version_path.read_text(encoding="utf-8")
    match = _VERSION_RE.search(text)
    if match is None:
        raise ValueError(f"Missing __version__ assignment in {version_path}")
    return match.group(2)


def _bump_version_with_files(
    new_version: str, *, repo_root: Path = REPO_ROOT, sync_lock: bool = True
) -> tuple[str, str, list[Path]]:
    """Bump semver across `_version.py`, versioned docs, and optionally `uv.lock`."""
    if not _SEMVER_RE.fullmatch(new_version):
        raise ValueError(f"Version must follow MAJOR.MINOR.PATCH (e.g. 0.0.4), got {new_version!r}")

    version_path = repo_root / "src" / "hullguard" / "_version.py"
    old_version = read_current_version(repo_root)
    version_text = version_path.read_text(encoding="utf-8")

    updated_text, count = _VERSION_RE.subn(rf'\1"{new_version}"', version_text, count=1)
    if count != 1:
        raise ValueError(f"Could not locate __version__ field in {version_path}")

    version_path.write_text(updated_text, encoding="utf-8")
    updated_files: list[Path] = [version_path]

    readme_path = repo_root / "README.md"
    if readme_path.is_file():
        readme_text = readme_path.read_text(encoding="utf-8")
        new_readme = _README_WHEEL_RE.sub(
            f"dist/hullguard-{new_version}-py3-none-any.whl", readme_text
        )
        if new_readme != readme_text:
            readme_path.write_text(new_readme, encoding="utf-8")
            updated_files.append(readme_path)

    security_path = repo_root / "SECURITY.md"
    if security_path.is_file():
        sec_text = security_path.read_text(encoding="utf-8")
        new_sec = _SECURITY_SUPPORTED_RE.sub(rf"\g<1>{new_version}\g<2>", sec_text)
        new_sec = _SECURITY_UNSUPPORTED_RE.sub(rf"\g<1>{new_version}\g<2>", new_sec)
        if new_sec != sec_text:
            security_path.write_text(new_sec, encoding="utf-8")
            updated_files.append(security_path)

    if sync_lock and (repo_root / "pyproject.toml").is_file():
        uv_bin = shutil.which("uv")
        if uv_bin is not None:
            lock_path = repo_root / "uv.lock"
            before_lock = lock_path.read_bytes() if lock_path.is_file() else None
            subprocess.run([uv_bin, "lock", "--offline"], cwd=repo_root, check=True)
            after_lock = lock_path.read_bytes() if lock_path.is_file() else None
            if after_lock != before_lock:
                updated_files.append(lock_path)

    return (old_version, new_version, updated_files)


def bump_version(
    new_version: str, *, repo_root: Path = REPO_ROOT, sync_lock: bool = True
) -> tuple[str, str]:
    """Validate semver `X.Y.Z` and update `_version.py`, docs, and `uv.lock`."""
    old_version, updated_version, _ = _bump_version_with_files(
        new_version, repo_root=repo_root, sync_lock=sync_lock
    )
    return (old_version, updated_version)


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


def verify_wheel(
    *,
    repo_root: Path = REPO_ROOT,
    wheel_path: Path | None = None,
    write_sha256: bool = False,
) -> Path:
    """Install the built wheel into a clean offline venv and verify without `orca`."""
    if wheel_path is None:
        version = read_current_version(repo_root)
        wheel = repo_root / "dist" / f"hullguard-{version}-py3-none-any.whl"
    elif wheel_path.is_absolute():
        wheel = wheel_path
    elif wheel_path.exists():
        wheel = wheel_path.resolve()
    else:
        wheel = (repo_root / wheel_path).resolve()

    if not wheel.is_file():
        raise FileNotFoundError(f"Expected built wheel not found: {wheel}")

    fixture = repo_root / "tests" / "fixtures" / "benchy_klipper.gcode"
    if not fixture.is_file():
        raise FileNotFoundError(f"Expected test fixture not found: {fixture}")

    wheel_match = _WHEEL_VERSION_RE.match(wheel.name)
    expected_version = wheel_match.group(1) if wheel_match else read_current_version(repo_root)

    base_python = resolve_python(repo_root)
    uv_bin = shutil.which("uv")
    clean_env = os.environ.copy()
    clean_env.pop("PYTHONPATH", None)

    with tempfile.TemporaryDirectory(prefix="hullguard_wheel_verify_") as tmp_dir:
        venv_dir = Path(tmp_dir) / "venv"
        if uv_bin is not None:
            venv_cmd = [uv_bin, "venv", str(venv_dir), "--python", str(base_python)]
        else:
            venv_cmd = [str(base_python), "-m", "venv", str(venv_dir)]
        subprocess.run(venv_cmd, cwd=repo_root, check=True)

        vpy = _venv_python(venv_dir)
        if vpy is None:
            raise FileNotFoundError(f"Virtualenv Python interpreter not found in {venv_dir}")

        if uv_bin is not None:
            install_cmd = [
                uv_bin,
                "pip",
                "install",
                "--python",
                str(vpy),
                "--no-deps",
                "--offline",
                str(wheel),
            ]
        else:
            install_cmd = [
                str(vpy),
                "-m",
                "pip",
                "install",
                "--no-deps",
                "--no-index",
                str(wheel),
            ]
        subprocess.run(install_cmd, cwd=repo_root, check=True)

        verify_expr = (
            "import hullguard; "
            f"assert hullguard.__version__ == {expected_version!r}; "
            "assert 'hullguard-schema' in hullguard.render_config_ui(); "
            "print(hullguard.__version__)"
        )
        subprocess.run(
            [str(vpy), "-c", verify_expr],
            cwd=tmp_dir,
            env=clean_env,
            check=True,
        )
        subprocess.run(
            [str(vpy), "-m", "hullguard.cli", "--inspect", str(fixture), "--json"],
            cwd=tmp_dir,
            env=clean_env,
            check=True,
        )

    if write_sha256:
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        dist_dir = repo_root / "dist"
        dist_dir.mkdir(parents=True, exist_ok=True)
        (dist_dir / "SHA256SUMS.txt").write_text(
            f"{digest}  {wheel.name}\n",
            encoding="utf-8",
        )

    return wheel


def _strip_code_spans(text: str) -> str:
    """Remove fenced code blocks and inline code spans before scanning links."""
    stripped = _FENCED_CODE_RE.sub("", text)
    return _INLINE_CODE_RE.sub("", stripped)


def _clean_md_target(raw_target: str) -> str:
    """Normalize a Markdown link target by stripping `<...>` and optional title."""
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        return target[1 : target.index(">")].strip()
    return re.split(r'\s+(?=["\'])', target, maxsplit=1)[0].strip()


def _iter_html_src_targets(scan_text: str) -> Iterator[tuple[str, str]]:
    """Yield `(attr_name, target)` pairs for HTML `src` and `srcset` attributes."""
    for match in _HTML_SRC_RE.finditer(scan_text):
        attr_name = match.group(1).lower()
        attr_val = match.group(2) if match.group(2) is not None else match.group(3)
        if attr_name == "src":
            target = attr_val.strip()
            if target:
                yield attr_name, target
        else:
            for entry in attr_val.split(","):
                parts = entry.strip().split()
                if parts:
                    yield attr_name, parts[0]


def validate_orca_cloud_doc(text: str, scan_text: str | None = None) -> list[str]:
    """Validate OrcaCloud-specific length, image, and link constraints."""
    if scan_text is None:
        scan_text = _strip_code_spans(text)

    errors: list[str] = []
    if not (100 <= len(text) <= 10000):
        errors.append(f"docs/orca-cloud.md: length {len(text)} must be between 100 and 10000")
    for match in _MD_LINK_RE.finditer(scan_text):
        is_img, _, raw_target = match.groups()
        target = _clean_md_target(raw_target)
        if is_img:
            if target.startswith(("//", "/")) or target.lower().startswith(_IGNORED_SCHEMES):
                errors.append(
                    f"docs/orca-cloud.md: image must use a repo-relative path, got {target!r}"
                )
        elif not target.startswith("https://"):
            errors.append(
                f"docs/orca-cloud.md: non-image link must use a full https:// URL, got {target!r}"
            )
    for match in _MD_BADGE_LINK_RE.finditer(scan_text):
        target = _clean_md_target(match.group(1))
        if not target.startswith("https://"):
            errors.append(
                f"docs/orca-cloud.md: non-image link must use a full https:// URL, got {target!r}"
            )
    for attr_name, src_candidate in _iter_html_src_targets(scan_text):
        if src_candidate.startswith(("//", "/")) or src_candidate.lower().startswith(
            _IGNORED_SCHEMES
        ):
            errors.append(
                f"docs/orca-cloud.md: HTML {attr_name} must use a repo-relative path, "
                f"got {src_candidate!r}"
            )
    return errors


def check_docs(*, repo_root: Path = REPO_ROOT) -> int:
    """Validate relative links/assets across docs and `docs/orca-cloud.md` constraints."""
    root_resolved = repo_root.resolve()
    doc_files: list[Path] = []
    for name in _ROOT_DOC_NAMES:
        candidate = repo_root / name
        if candidate.is_file():
            doc_files.append(candidate)

    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        doc_files.extend(sorted(docs_dir.rglob("*.md")))

    errors: list[str] = []

    def _check_relative_target(source_file: Path, raw_target: str, label: str) -> None:
        target = raw_target.strip()
        if (
            not target
            or target.startswith("#")
            or target.startswith("//")
            or target.lower().startswith(_IGNORED_SCHEMES)
        ):
            return

        rel_source = source_file.relative_to(repo_root).as_posix()
        rel_part = target.split("#", 1)[0].split("?", 1)[0]
        if not rel_part:
            return
        if rel_part.startswith("/"):
            errors.append(f"{rel_source}: non-relative {label} path: {raw_target}")
            return

        resolved = (source_file.parent / rel_part).resolve()
        if not resolved.is_relative_to(root_resolved):
            errors.append(f"{rel_source}: {label} escapes repository root: {raw_target}")
            return
        if not resolved.exists():
            errors.append(f"{rel_source}: broken {label}: {raw_target}")

    orca_cloud = docs_dir / "orca-cloud.md"
    orca_cloud_content: tuple[str, str] | None = None

    for doc_file in doc_files:
        raw_text = doc_file.read_text(encoding="utf-8")
        scan_text = _strip_code_spans(raw_text)
        if doc_file == orca_cloud:
            orca_cloud_content = (raw_text, scan_text)
        for match in _MD_LINK_RE.finditer(scan_text):
            is_img, _, raw_target = match.groups()
            target = _clean_md_target(raw_target)
            _check_relative_target(doc_file, target, "image" if is_img else "link")

        for match in _MD_BADGE_LINK_RE.finditer(scan_text):
            target = _clean_md_target(match.group(1))
            _check_relative_target(doc_file, target, "link")

        for attr_name, target in _iter_html_src_targets(scan_text):
            _check_relative_target(doc_file, target, attr_name)

    if orca_cloud_content is not None:
        oc_text, oc_scan = orca_cloud_content
        errors.extend(validate_orca_cloud_doc(oc_text, oc_scan))

    if errors:
        formatted = "\n".join(f"  - {err}" for err in errors)
        raise ValueError(f"Documentation validation failed:\n{formatted}")

    return len(doc_files)


def _resolve_npm() -> str:
    """Resolve the `npm` executable (handling `npm.cmd` on Windows)."""
    npm_bin = shutil.which("npm")
    if npm_bin is None and os.name == "nt":
        npm_bin = shutil.which("npm.cmd")
    if npm_bin is None:
        raise FileNotFoundError(
            "Node.js >=22 / `npm` was not found on PATH. Install Node.js >=22 to use UI commands."
        )
    return npm_bin


def _require_ui_node_modules(repo_root: Path) -> Path:
    """Return `<repo_root>/ui/node_modules`, raising if dependencies are not installed."""
    node_modules = repo_root / "ui" / "node_modules"
    if not node_modules.is_dir():
        raise FileNotFoundError(
            f"UI dependencies are missing ({node_modules} not found). "
            "Run `python scripts/dev.py ui-install` (or `npm --prefix ui ci`) first."
        )
    return node_modules


def compute_ui_input_hash(repo_root: Path) -> str:
    """Compute a deterministic SHA-256 hash over Config UI source and config inputs."""
    candidates: list[Path] = []
    ui_src = repo_root / "ui" / "src"
    if ui_src.is_dir():
        candidates.extend(path for path in ui_src.rglob("*") if path.is_file())
    for rel_str in _UI_HASH_STATIC_FILES:
        candidate = repo_root / rel_str
        if candidate.is_file():
            candidates.append(candidate)

    entries = sorted({path.relative_to(repo_root).as_posix(): path for path in candidates}.items())
    hasher = hashlib.sha256()
    for rel_posix, path in entries:
        hasher.update(rel_posix.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(path.read_bytes())
    return hasher.hexdigest()


def ui_install(*, repo_root: Path = REPO_ROOT) -> None:
    """Install locked Config UI dependencies via `npm --prefix ui ci`."""
    npm_bin = _resolve_npm()
    ui_dir = repo_root / "ui"
    subprocess.run([npm_bin, "--prefix", str(ui_dir), "ci"], cwd=repo_root, check=True)


def ui_dev(*, repo_root: Path = REPO_ROOT) -> None:
    """Start the Vite dev server for the Config UI."""
    _require_ui_node_modules(repo_root)
    npm_bin = _resolve_npm()
    ui_dir = repo_root / "ui"
    subprocess.run([npm_bin, "--prefix", str(ui_dir), "run", "dev"], cwd=repo_root, check=True)


def ui_build(*, repo_root: Path = REPO_ROOT) -> None:
    """Build the Config UI via Vite and record the input hash stamp."""
    _require_ui_node_modules(repo_root)
    npm_bin = _resolve_npm()
    ui_dir = repo_root / "ui"
    subprocess.run([npm_bin, "--prefix", str(ui_dir), "run", "build"], cwd=repo_root, check=True)
    stamp_path = repo_root / _UI_BUILD_STAMP_REL
    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    stamp_path.write_text(f"{compute_ui_input_hash(repo_root)}\n", encoding="utf-8")


def ui_test(*, repo_root: Path = REPO_ROOT) -> None:
    """Run Config UI unit tests via Vitest."""
    _require_ui_node_modules(repo_root)
    npm_bin = _resolve_npm()
    ui_dir = repo_root / "ui"
    subprocess.run([npm_bin, "--prefix", str(ui_dir), "test"], cwd=repo_root, check=True)


def ui_lint(*, repo_root: Path = REPO_ROOT) -> None:
    """Run Biome lint, Biome format check, and TypeScript typecheck for `ui/`."""
    _require_ui_node_modules(repo_root)
    npm_bin = _resolve_npm()
    ui_dir = repo_root / "ui"
    for script in ("lint", "format:check", "typecheck"):
        subprocess.run(
            [npm_bin, "--prefix", str(ui_dir), "run", script],
            cwd=repo_root,
            check=True,
        )


def ui_check(*, repo_root: Path = REPO_ROOT) -> None:
    """Run `ui_lint`, `ui_test`, and `ui_build` sequentially."""
    ui_lint(repo_root=repo_root)
    ui_test(repo_root=repo_root)
    ui_build(repo_root=repo_root)


def ensure_ui_built(repo_root: Path = REPO_ROOT) -> bool:
    """Ensure the bundled Config UI HTML is up-to-date; return True if rebuilt."""
    if not (repo_root / "ui" / "package.json").is_file():
        return False

    html_path = repo_root / _UI_ASSET_HTML_REL
    if os.environ.get("HULLGUARD_SKIP_UI_BUILD") == "1" and html_path.is_file():
        return False

    stamp_path = repo_root / _UI_BUILD_STAMP_REL
    if (
        html_path.is_file()
        and stamp_path.is_file()
        and stamp_path.read_text(encoding="utf-8").strip() == compute_ui_input_hash(repo_root)
    ):
        return False

    ui_build(repo_root=repo_root)
    return True


def run_tests(*, repo_root: Path = REPO_ROOT, coverage: bool = False) -> None:
    """Run pytest and the CLI `--verify-idempotent` smoke test."""
    ensure_ui_built(repo_root)
    py = resolve_python(repo_root)
    env = _src_pythonpath_env(repo_root)
    pytest_cmd = [str(py), "-m", "pytest"]
    if coverage:
        pytest_cmd.extend(["--cov=hullguard", "--cov-report=term-missing", "--cov-report=xml"])
    pytest_cmd.extend(["-q", "tests/"])
    subprocess.run(
        pytest_cmd,
        cwd=repo_root,
        env=env,
        check=True,
    )

    fixture = repo_root / "tests" / "fixtures" / "benchy_klipper.gcode"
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
        description=(
            "Local development helper for testing, building, verifying, and bumping HullGuard."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    test_p = sub.add_parser("test", help="Run pytest and CLI idempotency smoke test.")
    test_p.add_argument(
        "--coverage",
        action="store_true",
        help="Run pytest with coverage reporting and generate coverage.xml.",
    )

    build_p = sub.add_parser("build", help="Build pure-Python wheel into dist/.")
    build_p.add_argument(
        "--online",
        action="store_true",
        help="Allow network access instead of `uv build --wheel --offline`.",
    )
    build_p.add_argument(
        "--verify",
        action="store_true",
        help="Verify the built wheel in an isolated offline venv immediately after building.",
    )

    bump_p = sub.add_parser("bump", help="Bump semver in _version.py, versioned docs, and uv.lock.")
    bump_p.add_argument("version", help="New MAJOR.MINOR.PATCH version string.")
    bump_p.add_argument(
        "--no-lock",
        action="store_true",
        help="Skip running `uv lock --offline` after updating version files.",
    )

    verify_p = sub.add_parser(
        "verify-wheel",
        help="Verify built wheel installs cleanly offline without orca.",
    )
    verify_p.add_argument(
        "--wheel",
        type=Path,
        default=None,
        help=(
            "Explicit path to a built .whl file "
            "(defaults to dist/hullguard-<version>-py3-none-any.whl)."
        ),
    )
    verify_p.add_argument(
        "--write-sha256",
        action="store_true",
        help="Write dist/SHA256SUMS.txt for the verified wheel.",
    )

    sub.add_parser(
        "check-docs",
        help="Validate relative documentation links/images and OrcaCloud description rules.",
    )
    sub.add_parser("ui-install", help="Install Config UI dependencies with `npm --prefix ui ci`.")
    sub.add_parser("ui-dev", help="Start the Config UI Vite dev server.")
    sub.add_parser("ui-build", help="Build the Config UI bundle via Vite.")
    sub.add_parser("ui-test", help="Run Config UI unit tests via Vitest.")
    sub.add_parser("ui-lint", help="Run Biome lint, format check, and TypeScript typecheck.")
    sub.add_parser("ui-check", help="Run ui-lint, ui-test, and ui-build.")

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
            run_tests(repo_root=REPO_ROOT, coverage=args.coverage)
            return 0
        if args.command == "build":
            wheel = build_wheel(repo_root=REPO_ROOT, offline=not args.online)
            print(f"Built wheel: {wheel}")
            if args.verify:
                verify_wheel(repo_root=REPO_ROOT, wheel_path=wheel)
                print(f"Verified wheel: {wheel}")
            return 0
        if args.command == "bump":
            old_ver, new_ver, updated = _bump_version_with_files(
                args.version, repo_root=REPO_ROOT, sync_lock=not args.no_lock
            )
            print(f"Bumped version: {old_ver} -> {new_ver}")
            for path in updated:
                try:
                    rel = path.relative_to(REPO_ROOT).as_posix()
                except ValueError:
                    rel = str(path)
                print(f"Updated: {rel}")
            return 0
        if args.command == "verify-wheel":
            wheel = verify_wheel(
                repo_root=REPO_ROOT,
                wheel_path=args.wheel,
                write_sha256=args.write_sha256,
            )
            print(f"Verified wheel: {wheel}")
            if args.write_sha256:
                print(f"Wrote checksum: {REPO_ROOT / 'dist' / 'SHA256SUMS.txt'}")
            return 0
        if args.command == "check-docs":
            checked = check_docs(repo_root=REPO_ROOT)
            print(f"Checked {checked} documentation files: all links valid.")
            return 0
        if args.command == "ui-install":
            ui_install(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-dev":
            ui_dev(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-build":
            ui_build(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-test":
            ui_test(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-lint":
            ui_lint(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-check":
            ui_check(repo_root=REPO_ROOT)
            return 0
    except (
        ValueError,
        RuntimeError,
        FileNotFoundError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        print(f"dev.py error: {exc}", file=sys.stderr)
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
