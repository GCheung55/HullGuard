"""Unit tests for scripts/dev.py local dev workflow (Issue #2)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_SCRIPT = REPO_ROOT / "scripts" / "dev.py"


def _load_dev_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("hullguard_dev_script", DEV_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_bump_version_updates_both_files_and_rejects_invalid_semver(tmp_path: Path) -> None:
    dev = _load_dev_module()
    (tmp_path / "src" / "hullguard").mkdir(parents=True)
    pyproject = tmp_path / "pyproject.toml"
    init_py = tmp_path / "src" / "hullguard" / "__init__.py"

    pyproject.write_text('[project]\nname = "hullguard"\nversion = "0.0.3"\n', encoding="utf-8")
    init_py.write_text('"""HullGuard"""\n__version__ = "0.0.3"\n', encoding="utf-8")

    old_v, new_v = dev.bump_version("0.0.4", repo_root=tmp_path)
    assert (old_v, new_v) == ("0.0.3", "0.0.4")
    assert dev.read_current_version(tmp_path) == "0.0.4"
    assert '__version__ = "0.0.4"' in init_py.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="MAJOR.MINOR.PATCH"):
        dev.bump_version("v0.0.5", repo_root=tmp_path)
    with pytest.raises(ValueError, match="MAJOR.MINOR.PATCH"):
        dev.bump_version("0.0", repo_root=tmp_path)

    # Unchanged after rejected bumps
    assert dev.read_current_version(tmp_path) == "0.0.4"
    assert dev.main(["bump", "not-semver"]) == 1


def test_dev_parser_subcommands_are_test_build_bump() -> None:
    dev = _load_dev_module()
    assert dev.main(["install-orca"]) == 2
