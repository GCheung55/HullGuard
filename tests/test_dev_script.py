"""Unit tests for scripts/dev.py local dev workflow."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType

import pytest

from tests._helpers import REPO_ROOT, count_path_opens, load_script_module


def _make_python_bin(venv_dir: Path) -> Path:
    py = venv_dir / "Scripts" / "python.exe" if os.name == "nt" else venv_dir / "bin" / "python"
    py.parent.mkdir(parents=True, exist_ok=True)
    py.write_text("", encoding="utf-8")
    return py


def _patch_which(
    monkeypatch: pytest.MonkeyPatch,
    dev: ModuleType,
    executables: Mapping[str, str] | None = None,
) -> None:
    mapping = dict(executables or {})

    def fake_which(name: str) -> str | None:
        return mapping.get(name)

    monkeypatch.setattr(dev.shutil, "which", fake_which)


def _patch_subprocess_run(
    monkeypatch: pytest.MonkeyPatch,
    dev: ModuleType,
    *,
    stdout: str = "",
    stderr: str = "",
    on_run: Callable[[list[str]], None] | None = None,
) -> list[tuple[list[str], dict[str, str] | None]]:
    calls: list[tuple[list[str], dict[str, str] | None]] = []

    def fake_run(
        cmd: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        **_kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        cmd_list = list(cmd)
        calls.append((cmd_list, None if env is None else dict(env)))
        if on_run is not None:
            on_run(cmd_list)
        return subprocess.CompletedProcess(
            args=cmd_list,
            returncode=0,
            stdout=stdout,
            stderr=stderr,
        )

    monkeypatch.setattr(dev.subprocess, "run", fake_run)
    return calls


def test_resolve_python_prefers_local_then_main_worktree_then_sys_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    worktree_root = tmp_path / "repo" / ".worktrees" / "feat-a"
    main_root = tmp_path / "repo"
    (worktree_root / "src").mkdir(parents=True)
    (main_root / ".git").mkdir(parents=True)

    # 1. Neither local nor main .venv exists -> sys.executable
    _patch_which(monkeypatch, dev)
    assert dev.resolve_python(worktree_root) == Path(sys.executable)

    # 2. Main worktree .venv discovered via git rev-parse --git-common-dir
    main_py = _make_python_bin(main_root / ".venv")
    _patch_which(monkeypatch, dev, {"git": "/usr/bin/git"})
    _patch_subprocess_run(monkeypatch, dev, stdout=str(main_root / ".git") + "\n")
    assert dev.resolve_python(
        worktree_root
    ) == main_py.resolve().parent.parent / main_py.relative_to(main_root / ".venv")

    # 3. Local .venv takes precedence over main worktree .venv
    local_py = _make_python_bin(worktree_root / ".venv")
    assert dev.resolve_python(worktree_root) == local_py


def test_run_tests_prepends_worktree_src_to_pythonpath_for_pytest_and_smoke(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "benchy_klipper.gcode").write_text(
        "; ok\n", encoding="utf-8"
    )
    local_py = _make_python_bin(tmp_path / ".venv")

    monkeypatch.setenv("PYTHONPATH", "/some/other/path")
    calls = _patch_subprocess_run(monkeypatch, dev)
    dev.run_tests(repo_root=tmp_path)

    assert len(calls) == 2
    expected_prefix = f"{tmp_path / 'src'}{os.pathsep}/some/other/path"
    assert calls[0][0] == [str(local_py), "-m", "pytest", "-q", "tests/"]
    assert calls[0][1] is not None
    assert calls[0][1]["PYTHONPATH"] == expected_prefix
    assert calls[1][0][:3] == [str(local_py), "-m", "hullguard.cli"]
    assert "--verify-idempotent" in calls[1][0]
    assert calls[1][1] is not None
    assert calls[1][1]["PYTHONPATH"] == expected_prefix

    calls.clear()
    dev.run_tests(repo_root=tmp_path, coverage=True)
    assert len(calls) == 2
    assert calls[0][0] == [
        str(local_py),
        "-m",
        "pytest",
        "--cov=hullguard",
        "--cov-report=term-missing",
        "--cov-report=xml",
        "-q",
        "tests/",
    ]
    assert calls[0][1] is not None
    assert calls[0][1]["PYTHONPATH"] == expected_prefix
    assert calls[1][0][:3] == [str(local_py), "-m", "hullguard.cli"]
    assert "--verify-idempotent" in calls[1][0]
    assert calls[1][1] is not None
    assert calls[1][1]["PYTHONPATH"] == expected_prefix

    forwarded: list[tuple[Path, bool]] = []

    def fake_run_tests(*, repo_root: Path = dev.REPO_ROOT, coverage: bool = False) -> None:
        forwarded.append((repo_root, coverage))

    monkeypatch.setattr(dev, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(dev, "run_tests", fake_run_tests)
    assert dev.main(["test"]) == 0
    assert dev.main(["test", "--coverage"]) == 0
    assert forwarded == [(tmp_path, False), (tmp_path, True)]


def test_bump_version_updates_version_file_and_rejects_invalid_semver(tmp_path: Path) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    (tmp_path / "src" / "hullguard").mkdir(parents=True)
    version_py = tmp_path / "src" / "hullguard" / "_version.py"
    version_py.write_text('"""HullGuard version"""\n__version__ = "0.0.3"\n', encoding="utf-8")

    old_v, new_v = dev.bump_version("0.0.4", repo_root=tmp_path, sync_lock=False)
    assert (old_v, new_v) == ("0.0.3", "0.0.4")
    assert dev.read_current_version(tmp_path) == "0.0.4"
    assert '__version__ = "0.0.4"' in version_py.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match=r"MAJOR\.MINOR\.PATCH"):
        dev.bump_version("v0.0.5", repo_root=tmp_path, sync_lock=False)
    with pytest.raises(ValueError, match=r"MAJOR\.MINOR\.PATCH"):
        dev.bump_version("0.0", repo_root=tmp_path, sync_lock=False)

    # Unchanged after rejected bumps
    assert dev.read_current_version(tmp_path) == "0.0.4"
    assert dev.main(["bump", "not-semver"]) == 1


def test_bump_version_syncs_docs_preserves_history_and_respects_no_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    (tmp_path / "src" / "hullguard").mkdir(parents=True)
    (tmp_path / "src" / "hullguard" / "_version.py").write_text(
        '__version__ = "0.0.4"\n', encoding="utf-8"
    )
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "hullguard"\n', encoding="utf-8")
    (tmp_path / "uv.lock").write_text("version = 1\n", encoding="utf-8")

    readme = tmp_path / "README.md"
    readme.write_text(
        "Migrates from `v0.0.1`\u2013`v0.0.3`.\n"
        "Download `hullguard-<version>-py3-none-any.whl`.\n"
        "```bash\npip install dist/hullguard-0.0.4-py3-none-any.whl\n```\n",
        encoding="utf-8",
    )
    security = tmp_path / "SECURITY.md"
    security.write_text(
        "| Version | Supported |\n"
        "| :--- | :--- |\n"
        "| `0.0.4` / `main` | Yes |\n"
        "| `< 0.0.4` | No (please upgrade) |\n",
        encoding="utf-8",
    )

    _patch_which(monkeypatch, dev, {"uv": "/usr/bin/uv"})
    lock_calls = _patch_subprocess_run(monkeypatch, dev)

    # sync_lock=False skips uv lock --offline
    old_v, new_v = dev.bump_version("0.0.5", repo_root=tmp_path, sync_lock=False)
    assert (old_v, new_v) == ("0.0.4", "0.0.5")
    assert lock_calls == []

    readme_text = readme.read_text(encoding="utf-8")
    assert "dist/hullguard-0.0.5-py3-none-any.whl" in readme_text
    assert "`v0.0.1`\u2013`v0.0.3`" in readme_text
    assert "hullguard-<version>-py3-none-any.whl" in readme_text

    sec_text = security.read_text(encoding="utf-8")
    assert "| `0.0.5` / `main` | Yes |" in sec_text
    assert "| `< 0.0.5` | No (please upgrade) |" in sec_text

    # sync_lock=True invokes uv lock --offline
    dev.bump_version("0.0.6", repo_root=tmp_path, sync_lock=True)
    assert [cmd for cmd, _ in lock_calls] == [["/usr/bin/uv", "lock", "--offline"]]

    # CLI bump --no-lock prints bumped version and updated files cleanly
    monkeypatch.setattr(dev, "REPO_ROOT", tmp_path)
    assert dev.main(["bump", "0.0.7", "--no-lock"]) == 0
    out = capsys.readouterr().out
    assert "Bumped version: 0.0.6 -> 0.0.7" in out
    assert "src/hullguard/_version.py" in out
    assert "README.md" in out
    assert "SECURITY.md" in out
    assert len(lock_calls) == 1


def test_verify_wheel_writes_sha256_and_supports_uv_and_pip_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    (tmp_path / "src" / "hullguard").mkdir(parents=True)
    (tmp_path / "src" / "hullguard" / "_version.py").write_text(
        '__version__ = "0.0.4"\n', encoding="utf-8"
    )
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "benchy_klipper.gcode").write_text(
        "; ok\n", encoding="utf-8"
    )

    # Missing wheel raises FileNotFoundError
    with pytest.raises(FileNotFoundError, match="Expected built wheel not found"):
        dev.verify_wheel(repo_root=tmp_path)

    wheel = tmp_path / "dist" / "hullguard-0.0.4-py3-none-any.whl"
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"fake-wheel-bytes")

    # Capture calls when uv is available
    _patch_which(monkeypatch, dev, {"uv": "/usr/bin/uv"})
    monkeypatch.setenv("PYTHONPATH", "/stale/path")

    def on_uv_run(cmd: list[str]) -> None:
        if len(cmd) >= 2 and cmd[1] == "venv":
            _make_python_bin(Path(cmd[2]))

    uv_calls = _patch_subprocess_run(monkeypatch, dev, on_run=on_uv_run)
    verified = dev.verify_wheel(repo_root=tmp_path, write_sha256=True)
    assert verified == wheel

    sha_file = tmp_path / "dist" / "SHA256SUMS.txt"
    expected_digest = hashlib.sha256(b"fake-wheel-bytes").hexdigest()
    assert sha_file.read_text(encoding="utf-8") == f"{expected_digest}  {wheel.name}\n"

    uv_cmds = [cmd for cmd, _ in uv_calls]
    assert any("--offline" in c and "--no-deps" in c for c in uv_cmds)
    assert any("hullguard.render_config_ui()" in " ".join(c) for c in uv_cmds)
    assert any("--inspect" in c and "--json" in c for c in uv_cmds)
    # Verification commands strip PYTHONPATH so installed wheel is tested in isolation
    last_uv_env = uv_calls[-1][1]
    assert last_uv_env is not None and "PYTHONPATH" not in last_uv_env

    # Fallback without uv uses venv + pip --no-deps --no-index
    _patch_which(monkeypatch, dev)

    def on_pip_run(cmd: list[str]) -> None:
        if len(cmd) >= 3 and cmd[1:3] == ["-m", "venv"]:
            _make_python_bin(Path(cmd[3]))

    pip_calls = _patch_subprocess_run(monkeypatch, dev, on_run=on_pip_run)
    dev.verify_wheel(repo_root=tmp_path, wheel_path=wheel)
    assert any(
        c[1:5] == ["-m", "pip", "install", "--no-deps"] and "--no-index" in c for c, _ in pip_calls
    )


@pytest.mark.parametrize("executables", [{"uv": "/usr/bin/uv"}, {}])
def test_verify_wheel_raises_when_venv_python_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    executables: dict[str, str],
) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    (tmp_path / "src" / "hullguard").mkdir(parents=True)
    (tmp_path / "src" / "hullguard" / "_version.py").write_text(
        '__version__ = "0.0.4"\n', encoding="utf-8"
    )
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "benchy_klipper.gcode").write_text(
        "; ok\n", encoding="utf-8"
    )
    wheel = tmp_path / "dist" / "hullguard-0.0.4-py3-none-any.whl"
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"fake-wheel-bytes")

    _patch_which(monkeypatch, dev, executables)
    calls = _patch_subprocess_run(monkeypatch, dev)

    with pytest.raises(FileNotFoundError, match="Virtualenv Python interpreter not found"):
        dev.verify_wheel(repo_root=tmp_path, wheel_path=wheel)

    assert len(calls) == 1


def test_check_docs_passes_on_repo_and_valid_tree_and_flags_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")

    # Passes on actual repository
    checked = dev.check_docs(repo_root=REPO_ROOT)
    assert checked >= 5

    # Valid synthetic tree (including code-block ignore, empty src/srcset, and srcset)
    (tmp_path / "docs" / "images").mkdir(parents=True)
    (tmp_path / "docs" / "images" / "hero.png").write_bytes(b"png")
    (tmp_path / "README.md").write_text(
        '<img src="docs/images/hero.png">\n'
        '<img src="">\n'
        '<source srcset="docs/images/hero.png">\n'
        '<source srcset=" , ">\n'
        "![hero](docs/images/hero.png)\n"
        "[External](https://example.com)\n"
        '`src="//ignored"` `[dead](missing.md)`\n',
        encoding="utf-8",
    )
    # Synthetic repository omitting docs/orca-cloud.md passes cleanly
    assert dev.check_docs(repo_root=tmp_path) == 1

    orca_cloud = tmp_path / "docs" / "orca-cloud.md"
    orca_cloud.write_text(
        "HullGuard plugin description for OrcaCloud. " * 3
        + '\n<img src=""><source srcset=" , ">\n'
        + "![Hero](images/hero.png)\n"
        + "[Repo](https://github.com/GCheung55/HullGuard)\n",
        encoding="utf-8",
    )
    with count_path_opens(monkeypatch, orca_cloud) as opens:
        assert dev.check_docs(repo_root=tmp_path) == 2
    assert opens.count == 1

    # Broken links and invalid orca-cloud links (including HTML src and srcset) fail clearly
    (tmp_path / "README.md").write_text(
        "[Missing](docs/missing.md)\n"
        '<img src="docs/images/nope.png">\n'
        '<source srcset="docs/images/missing2.png 2x">\n',
        encoding="utf-8",
    )
    orca_cloud.write_text(
        "Too short\n![Remote](https://example.com/img.png)\n[Relative](../README.md)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError) as exc_info:
        dev.check_docs(repo_root=tmp_path)
    msg = str(exc_info.value)
    assert "docs/missing.md" in msg
    assert "docs/images/nope.png" in msg
    assert "docs/images/missing2.png" in msg
    assert "between 100 and 10000" in msg
    assert "repo-relative path" in msg
    assert "full https:// URL" in msg

    # Invalid HTML src and srcset in docs/orca-cloud.md report cleanly
    (tmp_path / "README.md").write_text("Valid README\n", encoding="utf-8")
    orca_cloud.write_text(
        "HullGuard plugin description for OrcaCloud. " * 3
        + '\n<img src="https://example.com/remote.png">\n'
        + '<source srcset="images/hero.png 1x, //cdn.example.com/hero@2x.png 2x">\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError) as html_exc_info:
        dev.check_docs(repo_root=tmp_path)
    html_msg = str(html_exc_info.value)
    assert (
        "docs/orca-cloud.md: HTML src must use a repo-relative path, "
        "got 'https://example.com/remote.png'" in html_msg
    )
    assert (
        "docs/orca-cloud.md: HTML srcset must use a repo-relative path, "
        "got '//cdn.example.com/hero@2x.png'" in html_msg
    )


def test_check_docs_validates_markdown_badge_outer_links(tmp_path: Path) -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    (tmp_path / "docs" / "images").mkdir(parents=True)
    (tmp_path / "docs" / "images" / "hero.png").write_bytes(b"png")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "hullguard"\n', encoding="utf-8")

    # 1. Valid outer link wrapping an image badge passes in README.md and docs/orca-cloud.md
    (tmp_path / "README.md").write_text(
        "[![badge](docs/images/hero.png)](pyproject.toml)\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "orca-cloud.md").write_text(
        "HullGuard plugin description for OrcaCloud. " * 3
        + "\n[![badge](images/hero.png)](https://github.com/GCheung55/HullGuard)\n",
        encoding="utf-8",
    )
    assert dev.check_docs(repo_root=tmp_path) == 2

    # 2. Broken relative outer link wrapping an image badge fails check_docs
    (tmp_path / "README.md").write_text(
        "[![badge](docs/images/hero.png)](does_not_exist.toml)\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"README\.md: broken link: does_not_exist\.toml"):
        dev.check_docs(repo_root=tmp_path)

    # 3. Relative outer link wrapping an image badge in docs/orca-cloud.md requires https://
    (tmp_path / "README.md").write_text(
        "[![badge](docs/images/hero.png)](pyproject.toml)\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "orca-cloud.md").write_text(
        "HullGuard plugin description for OrcaCloud. " * 3
        + "\n[![badge](images/hero.png)](../README.md)\n",
        encoding="utf-8",
    )
    with pytest.raises(
        ValueError,
        match=(
            r"docs/orca-cloud\.md: non-image link must use a full https:// URL, "
            r"got '\.\./README\.md'"
        ),
    ):
        dev.check_docs(repo_root=tmp_path)


def test_dev_parser_subcommands_and_flags() -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    parser = dev.build_parser()

    test_args = parser.parse_args(["test"])
    assert test_args.command == "test"
    assert test_args.coverage is False

    test_cov_args = parser.parse_args(["test", "--coverage"])
    assert test_cov_args.command == "test"
    assert test_cov_args.coverage is True

    build_args = parser.parse_args(["build", "--online", "--verify"])
    assert build_args.command == "build"
    assert build_args.online is True
    assert build_args.verify is True

    bump_args = parser.parse_args(["bump", "0.0.5", "--no-lock"])
    assert bump_args.command == "bump"
    assert bump_args.version == "0.0.5"
    assert bump_args.no_lock is True

    verify_args = parser.parse_args(
        ["verify-wheel", "--wheel", "dist/custom.whl", "--write-sha256"]
    )
    assert verify_args.command == "verify-wheel"
    assert verify_args.wheel == Path("dist/custom.whl")
    assert verify_args.write_sha256 is True

    assert parser.parse_args(["check-docs"]).command == "check-docs"
    assert dev.main(["install-orca"]) == 2


def test_pyproject_uses_pep639_license_metadata_without_deprecated_classifier() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]

    assert project["license"] == "AGPL-3.0-or-later"
    assert "LICENSE" in project["license-files"]
    assert not any(c.startswith("License ::") for c in project["classifiers"])
