"""Unit and integration tests for Slice 6: OrcaSlicer plugin adapter & packaging."""

from __future__ import annotations

import importlib
import json
import shutil
import sys
import tempfile
import types
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import pytest

from tests._helpers import FIXTURES_DIR


@dataclass
class _FakeResult:
    kind: str
    message: str = ""
    error_code: Any = None


class _FakeStep(Enum):
    psInfill = "psInfill"
    psGCodePostProcess = "psGCodePostProcess"


class _FakePluginResult(Enum):
    RecoverableError = "RecoverableError"


@pytest.fixture()
def mock_orca(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.SimpleNamespace]:
    """Install a synthetic `orca` + `orca.slicing` host bridge for testing."""
    registered_plugins: list[type[Any]] = []
    registered_capabilities: list[type[Any]] = []

    class _Base:
        pass

    class _SlicingPipelineCapabilityBase:
        def __init__(self, raw_config: Any = "{}") -> None:
            self._raw_config = raw_config

        def get_config(self) -> Any:
            return self._raw_config

    class _ExecutionResult:
        @staticmethod
        def success(msg: str = "") -> _FakeResult:
            return _FakeResult(kind="success", message=msg)

        @staticmethod
        def skipped(reason: str) -> _FakeResult:
            return _FakeResult(kind="skipped", message=reason)

        @staticmethod
        def failure(error_code: Any, msg: str) -> _FakeResult:
            return _FakeResult(kind="failure", message=msg, error_code=error_code)

    class _SlicingPipelineContext:
        def __init__(self, step: _FakeStep, gcode_path: Any) -> None:
            self.step = step
            self.gcode_path = gcode_path

    def _plugin_decorator(cls: type[Any]) -> type[Any]:
        registered_plugins.append(cls)
        return cls

    def _register_capability(cap_cls: type[Any]) -> None:
        registered_capabilities.append(cap_cls)

    slicing_mod = types.ModuleType("orca.slicing")
    slicing_mod.Step = _FakeStep  # type: ignore[attr-defined]
    slicing_mod.SlicingPipelineCapabilityBase = _SlicingPipelineCapabilityBase  # type: ignore[attr-defined]
    slicing_mod.SlicingPipelineContext = _SlicingPipelineContext  # type: ignore[attr-defined]

    orca_mod = types.ModuleType("orca")
    orca_mod.base = _Base  # type: ignore[attr-defined]
    orca_mod.plugin = _plugin_decorator  # type: ignore[attr-defined]
    orca_mod.register_capability = _register_capability  # type: ignore[attr-defined]
    orca_mod.ExecutionResult = _ExecutionResult  # type: ignore[attr-defined]
    orca_mod.PluginResult = _FakePluginResult  # type: ignore[attr-defined]
    orca_mod.slicing = slicing_mod  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "orca", orca_mod)
    monkeypatch.setitem(sys.modules, "orca.slicing", slicing_mod)
    sys.modules.pop("hullguard.orca_plugin", None)

    import hullguard

    importlib.reload(hullguard)
    plugin_mod = importlib.import_module("hullguard.orca_plugin")

    yield types.SimpleNamespace(
        orca=orca_mod,
        slicing=slicing_mod,
        hullguard=hullguard,
        plugin_mod=plugin_mod,
        registered_plugins=registered_plugins,
        registered_capabilities=registered_capabilities,
        Context=_SlicingPipelineContext,
    )

    sys.modules.pop("hullguard.orca_plugin", None)


def test_headless_isolation_without_orca() -> None:
    # Core modules must never require `orca`
    core_modules = [
        "hullguard.models",
        "hullguard.config",
        "hullguard.config_ui",
        "hullguard.parser",
        "hullguard.analyzer",
        "hullguard.solver",
        "hullguard.rewriter",
        "hullguard.pipeline",
        "hullguard.inspector",
        "hullguard.cli",
    ]
    for mod in core_modules:
        assert mod in sys.modules or importlib.import_module(mod) is not None


def test_plugin_registration_and_top_level_exports(
    mock_orca: types.SimpleNamespace,
) -> None:
    plugin_cls = mock_orca.hullguard.HullGuardPlugin
    cap_cls = mock_orca.hullguard.HullGuardCapability

    assert plugin_cls in mock_orca.registered_plugins
    plugin_cls().register_capabilities()
    assert cap_cls in mock_orca.registered_capabilities

    cap = cap_cls()
    name = cap.get_name()
    assert name == "HullGuard - Post-Processor"
    assert ";" not in name

    defaults = cap.get_default_config()
    assert json.loads(json.dumps(defaults)) == defaults
    assert defaults["enabled"] is True
    assert "enable_flow_attenuation" not in defaults
    assert defaults["m82_resync_mode"] == "local_g92"

    assert cap.has_config_ui() is True
    ui_html = cap.get_config_ui()
    assert isinstance(ui_html, str)
    assert "hullguard-schema" in ui_html


def test_non_target_step_is_noop(mock_orca: types.SimpleNamespace, tmp_path: Path) -> None:
    cap = mock_orca.plugin_mod.HullGuardCapability()
    missing_path = tmp_path / "does_not_exist.gcode"
    ctx = mock_orca.Context(_FakeStep.psInfill, str(missing_path))

    res = cap.execute(ctx)
    assert res.kind == "success"
    assert res.message == ""


@pytest.mark.parametrize("fixture_name", ["benchy_klipper.gcode", "benchy_bambu.gcode"])
def test_execute_postprocess_and_idempotency(
    mock_orca: types.SimpleNamespace, tmp_path: Path, fixture_name: str
) -> None:
    target = tmp_path / fixture_name
    shutil.copyfile(FIXTURES_DIR / fixture_name, target)
    cap = mock_orca.plugin_mod.HullGuardCapability()
    ctx = mock_orca.Context(_FakeStep.psGCodePostProcess, str(target))

    first = cap.execute(ctx)
    assert first.kind == "success"
    assert "HullGuard applied" in first.message
    snapshot = target.read_bytes()

    second = cap.execute(ctx)
    assert second.kind == "skipped"
    assert "Already processed" in second.message
    assert target.read_bytes() == snapshot


def test_config_resolution_overrides_empty_and_disabled(
    mock_orca: types.SimpleNamespace, tmp_path: Path
) -> None:
    target = tmp_path / "klipper.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)

    cap_cls = mock_orca.plugin_mod.HullGuardCapability
    # Custom override adjusts multiplier and limits propagation
    cap_override = cap_cls(
        json.dumps(
            {
                "solid_flow_mult": 0.90,
                "propagate_layers": 0,
            }
        )
    )
    res = cap_override.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(target)))
    assert res.kind == "success"
    assert "flagged=[4]" in res.message
    assert "scaled=2" in res.message

    # Empty, whitespace, and None get_config() fall back to defaults
    for raw_empty in ("", "   ", None):
        target2 = tmp_path / f"empty_{id(raw_empty)}.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target2)
        res_empty = cap_cls(raw_empty).execute(
            mock_orca.Context(_FakeStep.psGCodePostProcess, str(target2))
        )
        assert res_empty.kind == "success"
        assert "flagged=[4, 5]" in res_empty.message

    # Disabled config skips cleanly leaving file untouched
    target3 = tmp_path / "disabled.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target3)
    orig = target3.read_bytes()
    res_dis = cap_cls(json.dumps({"enabled": False})).execute(
        mock_orca.Context(_FakeStep.psGCodePostProcess, str(target3))
    )
    assert res_dis.kind == "skipped"
    assert target3.read_bytes() == orig


def test_legacy_config_migration_and_unknown_key_failure(
    mock_orca: types.SimpleNamespace, tmp_path: Path
) -> None:
    cap_cls = mock_orca.plugin_mod.HullGuardCapability

    # 1. Legacy v0.0.2/v0.0.3 config with deprecated speed keys applies cleanly
    applied_target = tmp_path / "legacy_apply.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", applied_target)
    legacy_apply = {
        "enable_flow_attenuation": True,
        "enable_speed_smoothing": True,
        "max_z_speed_step_mm_s": 25.0,
        "min_outer_wall_speed_mm_s": 40.0,
        "min_speed_anchor_layer": 2,
        "outer_wall_types": ["Outer wall"],
        "solid_flow_mult": 0.90,
        "propagate_layers": 0,
    }
    res_ok = cap_cls(json.dumps(legacy_apply)).execute(
        mock_orca.Context(_FakeStep.psGCodePostProcess, str(applied_target))
    )
    assert res_ok.kind == "success"
    assert "flagged=[4]" in res_ok.message

    # 2. Legacy enable_flow_attenuation=False folds into enabled=False (SKIPPED)
    skipped_target = tmp_path / "legacy_disabled.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", skipped_target)
    orig = skipped_target.read_bytes()
    res_skip = cap_cls(
        json.dumps(
            {
                "enabled": True,
                "enable_flow_attenuation": False,
                "enable_speed_smoothing": False,
            }
        )
    ).execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(skipped_target)))
    assert res_skip.kind == "skipped"
    assert skipped_target.read_bytes() == orig

    # 3. Unknown key alongside deprecated keys still fails closed with RecoverableError
    err_target = tmp_path / "legacy_unknown.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", err_target)
    err_orig = err_target.read_bytes()
    res_err = cap_cls(
        json.dumps({"enable_speed_smoothing": True, "unknown_future_key": 123})
    ).execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(err_target)))
    assert res_err.kind == "failure"
    assert res_err.error_code is _FakePluginResult.RecoverableError
    assert err_target.read_bytes() == err_orig


def test_binary_bgcode_skipped_not_failure(
    mock_orca: types.SimpleNamespace, tmp_path: Path
) -> None:
    bgcode = tmp_path / "model.bgcode"
    bgcode.write_bytes(b"GCDE\x01\x00\x00\x00data")
    cap = mock_orca.plugin_mod.HullGuardCapability()
    res = cap.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(bgcode)))
    assert res.kind == "skipped"


@pytest.mark.parametrize(
    "bad_raw_cfg",
    [
        "{bad json",
        "[]",
        "123",
        json.dumps({"min_solid_e_mm": "15"}),
        json.dumps({"solid_flow_mult": 0.5}),
        json.dumps({"unknown_key": True}),
        ["not", "a", "string"],
    ],
)
def test_bad_plugin_config_returns_recoverable_error(
    mock_orca: types.SimpleNamespace, tmp_path: Path, bad_raw_cfg: Any
) -> None:
    target = tmp_path / "ok.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
    orig = target.read_bytes()

    cap = mock_orca.plugin_mod.HullGuardCapability(bad_raw_cfg)
    res = cap.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(target)))
    assert res.kind == "failure"
    assert res.error_code is _FakePluginResult.RecoverableError
    assert target.read_bytes() == orig


def test_runtime_errors_and_sandbox_permission_error_return_recoverable_error(
    mock_orca: types.SimpleNamespace,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cap = mock_orca.plugin_mod.HullGuardCapability()

    # 1. Malformed G-code
    bad_gcode = tmp_path / "bad.gcode"
    bad_bytes = b"M83\n;LAYER_CHANGE\n;TYPE:Internal solid infill\nG1 X10 Y10 Eabc\n"
    bad_gcode.write_bytes(bad_bytes)
    res_bad = cap.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(bad_gcode)))
    assert res_bad.kind == "failure"
    assert res_bad.error_code is _FakePluginResult.RecoverableError
    assert bad_gcode.read_bytes() == bad_bytes

    # 2. Missing / invalid ctx.gcode_path
    res_empty_path = cap.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, ""))
    assert res_empty_path.kind == "failure"
    assert res_empty_path.error_code is _FakePluginResult.RecoverableError

    res_missing_file = cap.execute(
        mock_orca.Context(_FakeStep.psGCodePostProcess, str(tmp_path / "missing.gcode"))
    )
    assert res_missing_file.kind == "failure"
    assert res_missing_file.error_code is _FakePluginResult.RecoverableError

    # 3. Simulated PluginAuditManager PermissionError on sibling temp file creation
    valid = tmp_path / "sandboxed.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", valid)
    orig = valid.read_bytes()

    def _deny_tmp(*args: Any, **kwargs: Any) -> Any:
        raise PermissionError("PluginAuditManager blocked sibling temp file")

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", _deny_tmp)
    res_perm = cap.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(valid)))
    assert res_perm.kind == "failure"
    assert res_perm.error_code is _FakePluginResult.RecoverableError
    assert valid.read_bytes() == orig


def test_non_orca_import_errors_propagate(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    import hullguard

    orig_import = builtins.__import__
    try:
        for exc_to_raise, should_raise in [
            (ModuleNotFoundError("No module named 'orca.slicing'", name="orca.slicing"), False),
            (
                ModuleNotFoundError("No module named 'missing_internal'", name="missing_internal"),
                True,
            ),
            (ImportError("cannot import name 'Step'"), True),
        ]:

            def _fake_import(
                name: str,
                _globals: Any = None,
                _locals: Any = None,
                fromlist: Any = (),
                level: int = 0,
                *,
                _exc: BaseException = exc_to_raise,
            ) -> Any:
                if name == "hullguard.orca_plugin":
                    raise _exc
                return orig_import(name, _globals, _locals, fromlist, level)

            with monkeypatch.context() as mp:
                mp.delitem(sys.modules, "hullguard.orca_plugin", raising=False)
                mp.setattr(builtins, "__import__", _fake_import)
                if should_raise:
                    with pytest.raises(type(exc_to_raise)):
                        importlib.reload(hullguard)
                else:
                    importlib.reload(hullguard)
                    assert "HullGuardCapability" not in hullguard.__all__
                    assert "HullGuardPlugin" not in hullguard.__all__
    finally:
        sys.modules.pop("hullguard.orca_plugin", None)
        importlib.reload(hullguard)


def test_recursion_error_on_nested_json_returns_recoverable_error(
    mock_orca: types.SimpleNamespace,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "nested_cfg.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
    orig = target.read_bytes()

    def _raise_recursion(*_args: Any, **_kwargs: Any) -> Any:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(mock_orca.plugin_mod.json, "loads", _raise_recursion)

    cap = mock_orca.plugin_mod.HullGuardCapability("{}")
    res = cap.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(target)))
    assert res.kind == "failure"
    assert res.error_code is _FakePluginResult.RecoverableError
    assert "Malformed or excessively nested configuration JSON" in res.message
    assert target.read_bytes() == orig


@pytest.mark.parametrize(
    "oversized_value",
    [
        pytest.param(10**309, id="10**309"),
        pytest.param(-(10**309), id="-10**309"),
    ],
)
def test_oversized_integer_in_plugin_config_returns_recoverable_error(
    mock_orca: types.SimpleNamespace,
    tmp_path: Path,
    oversized_value: int,
) -> None:
    target = tmp_path / "oversized_cfg.gcode"
    shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
    orig = target.read_bytes()

    cap = mock_orca.plugin_mod.HullGuardCapability(json.dumps({"solid_flow_mult": oversized_value}))
    res = cap.execute(mock_orca.Context(_FakeStep.psGCodePostProcess, str(target)))
    assert res.kind == "failure"
    assert res.error_code is _FakePluginResult.RecoverableError
    assert (
        res.message
        == "HullGuard recoverable error: solid_flow_mult must be finite and within [0.75, 1.0]"
    )
    assert target.read_bytes() == orig
