"""CLI entrypoint, `--version`, `python -m hullguard`, and console-script tests (Issue #34)."""

from __future__ import annotations

import importlib
import importlib.metadata
import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from hullguard import __version__
from hullguard.cli import main as cli_main
from tests._helpers import FIXTURES_DIR


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_cli_main_version_flags(flag: str, capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_main([flag])
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.out.strip() == f"hullguard {__version__}"
    assert captured.err == ""


def test_cli_main_help_uses_hullguard_prog(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = cli_main(["--help"])
    captured = capsys.readouterr()
    assert rc == 0
    assert "usage: hullguard " in captured.out
    assert "-V, --version" in captured.out
    assert "hullguard.cli" not in captured.out
    assert captured.err == ""


def test_dunder_main_executes_cli_main(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = importlib.import_module("hullguard.__main__")
    assert mod is not None
    monkeypatch.delitem(sys.modules, "hullguard.__main__", raising=False)

    monkeypatch.setattr(sys, "argv", ["hullguard", "--version"])
    with pytest.raises(SystemExit) as exc_info:
        runpy.run_module("hullguard", run_name="__main__")
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == f"hullguard {__version__}"


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_python_m_hullguard_version(flag: str) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "hullguard", flag],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout.strip() == f"hullguard {__version__}"
    assert proc.stderr == ""


def test_python_m_hullguard_help() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "hullguard", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "usage: hullguard " in proc.stdout
    assert "-V, --version" in proc.stdout
    assert "hullguard.cli" not in proc.stdout
    assert proc.stderr == ""


def test_console_script_entrypoint_version() -> None:
    eps = importlib.metadata.entry_points(group="console_scripts").select(name="hullguard")
    assert any(ep.value == "hullguard.cli:main" for ep in eps)

    script_name = "hullguard.exe" if os.name == "nt" else "hullguard"
    candidate = Path(sys.executable).parent / script_name
    exe = str(candidate) if candidate.is_file() else shutil.which("hullguard")
    assert exe is not None, "Expected installed `hullguard` console script"

    proc = subprocess.run(
        [exe, "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout.strip() == f"hullguard {__version__}"
    assert proc.stderr == ""


@pytest.mark.parametrize("oversized_value", [10**309, -(10**309)])
def test_cli_main_oversized_integer_in_config_returns_clean_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    oversized_value: int,
) -> None:
    cfg_path = tmp_path / "oversized.json"
    cfg_path.write_text(json.dumps({"solid_flow_mult": oversized_value}), encoding="utf-8")

    rc = cli_main(
        ["--config", str(cfg_path), "--inspect", str(FIXTURES_DIR / "benchy_klipper.gcode")]
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.out == ""
    assert "hullguard error:" in captured.err
    assert "solid_flow_mult" in captured.err
    assert "must be finite and within" in captured.err
    assert "Traceback" not in captured.err
    assert "OverflowError" not in captured.err
    assert "0000000000" not in captured.err
