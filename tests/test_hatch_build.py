"""Unit tests for the Hatchling custom Config UI build hook (hatch_build.py)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

import hatch_build


def _make_hook(
    root: Path,
    *,
    target_name: str = "wheel",
) -> hatch_build.CustomBuildHook:
    return hatch_build.CustomBuildHook(
        root=str(root),
        config={},
        build_config={},
        metadata=None,  # type: ignore[arg-type]
        directory=str(root / "dist"),
        target_name=target_name,
    )


def _seed_ui_tree(root: Path, *, with_node_modules: bool = True, with_html: bool = False) -> None:
    (root / "ui").mkdir(parents=True, exist_ok=True)
    if with_node_modules:
        (root / "ui" / "node_modules").mkdir(parents=True, exist_ok=True)
    if with_html:
        html_path = root / "src" / "hullguard" / "assets" / "config_ui.html"
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text("<html>ok</html>", encoding="utf-8")


def test_hook_skips_editable_and_unsupported_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(list(cmd))
        return subprocess.CompletedProcess(args=cmd, returncode=0)

    monkeypatch.setattr(hatch_build.subprocess, "run", fake_run)

    _make_hook(tmp_path, target_name="wheel").initialize("editable", {})
    _make_hook(tmp_path, target_name="custom").initialize("standard", {})
    assert calls == []


@pytest.mark.parametrize("target_name", ["sdist", "wheel"])
def test_hook_runs_npm_build_for_sdist_and_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target_name: str
) -> None:
    _seed_ui_tree(tmp_path, with_node_modules=True, with_html=False)
    monkeypatch.delenv("HULLGUARD_SKIP_UI_BUILD", raising=False)
    monkeypatch.setattr(hatch_build.shutil, "which", lambda name: "/opt/node/npm")

    calls: list[tuple[list[str], Path | None, bool]] = []

    def fake_run(
        cmd: list[str], *, cwd: Path | None = None, check: bool = False, **kwargs: Any
    ) -> subprocess.CompletedProcess[bytes]:
        calls.append((list(cmd), cwd, check))
        return subprocess.CompletedProcess(args=cmd, returncode=0)

    monkeypatch.setattr(hatch_build.subprocess, "run", fake_run)
    _make_hook(tmp_path, target_name=target_name).initialize("standard", {})

    assert calls == [
        (["/opt/node/npm", "--prefix", str(tmp_path / "ui"), "run", "build"], tmp_path, True)
    ]


def test_hook_reuses_prebuilt_html_for_wheel_without_node_modules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_ui_tree(tmp_path, with_node_modules=False, with_html=True)
    monkeypatch.delenv("HULLGUARD_SKIP_UI_BUILD", raising=False)
    monkeypatch.setattr(hatch_build.shutil, "which", lambda name: None)

    calls: list[list[str]] = []
    monkeypatch.setattr(
        hatch_build.subprocess,
        "run",
        lambda cmd, **kwargs: calls.append(list(cmd)),
    )

    _make_hook(tmp_path, target_name="wheel").initialize("standard", {})
    assert calls == []


def test_hook_honors_skip_env_when_html_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_ui_tree(tmp_path, with_node_modules=False, with_html=True)
    monkeypatch.setenv("HULLGUARD_SKIP_UI_BUILD", "1")
    monkeypatch.setattr(hatch_build.shutil, "which", lambda name: None)

    calls: list[list[str]] = []
    monkeypatch.setattr(
        hatch_build.subprocess,
        "run",
        lambda cmd, **kwargs: calls.append(list(cmd)),
    )

    _make_hook(tmp_path, target_name="sdist").initialize("standard", {})
    assert calls == []


def test_hook_raises_when_node_modules_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_ui_tree(tmp_path, with_node_modules=False, with_html=False)
    monkeypatch.delenv("HULLGUARD_SKIP_UI_BUILD", raising=False)

    with pytest.raises(RuntimeError, match=r"python scripts/dev\.py ui-install"):
        _make_hook(tmp_path, target_name="wheel").initialize("standard", {})


def test_hook_raises_when_npm_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_ui_tree(tmp_path, with_node_modules=True, with_html=False)
    monkeypatch.delenv("HULLGUARD_SKIP_UI_BUILD", raising=False)
    monkeypatch.setattr(hatch_build.shutil, "which", lambda name: None)

    with pytest.raises(RuntimeError, match=r"Node\.js >=22"):
        _make_hook(tmp_path, target_name="wheel").initialize("standard", {})


def test_hook_uses_windows_npm_cmd_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types

    _seed_ui_tree(tmp_path, with_node_modules=True, with_html=False)
    monkeypatch.setattr(
        hatch_build,
        "os",
        types.SimpleNamespace(name="nt", environ={}),
    )
    monkeypatch.setattr(
        hatch_build.shutil,
        "which",
        lambda name: r"C:\nodejs\npm.cmd" if name == "npm.cmd" else None,
    )

    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(list(cmd))
        return subprocess.CompletedProcess(args=cmd, returncode=0)

    monkeypatch.setattr(hatch_build.subprocess, "run", fake_run)
    _make_hook(tmp_path, target_name="wheel").initialize("standard", {})
    assert calls == [[r"C:\nodejs\npm.cmd", "--prefix", str(tmp_path / "ui"), "run", "build"]]
