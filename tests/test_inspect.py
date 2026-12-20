"""Unit and CLI tests for HullGuard read-only diagnostic inspector (Issue #1)."""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from hullguard import (
    HullGuardConfig,
    InspectionReport,
    LayerStats,
    PipelineStatus,
    analyze_stream,
    compute_layer_flow_multipliers,
    diagnose_layer_flow_multipliers,
    format_inspection_report,
    inspect_gcode_file,
    process_gcode_file,
    read_3mf_settings,
)
from hullguard.cli import main as cli_main

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _layer(
    index: int,
    *,
    z_height: float | None = None,
    solid_infill_e: float = 0.0,
    total_solid_e: float | None = None,
    sparse_infill_e: float = 0.0,
    bridge_e: float = 0.0,
    internal_bridge_e: float = 0.0,
    top_surface_e: float = 0.0,
) -> LayerStats:
    return LayerStats(
        index=index,
        z_height=z_height if z_height is not None else round((index + 1) * 0.2, 4),
        layer_height=0.2,
        solid_infill_e=solid_infill_e,
        total_solid_e=solid_infill_e if total_solid_e is None else total_solid_e,
        sparse_infill_e=sparse_infill_e,
        bridge_e=bridge_e,
        internal_bridge_e=internal_bridge_e,
        top_surface_e=top_surface_e,
    )


def _write_synthetic_3mf(
    path: Path, *, settings: dict[str, object] | None = None, raw_config: bytes | None = None
) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        if raw_config is not None:
            zf.writestr("Metadata/project_settings.config", raw_config)
        elif settings is not None:
            zf.writestr("Metadata/project_settings.config", json.dumps(settings))
        else:
            zf.writestr("3D/3dmodel.model", "<model />")


class TestDiagnoseLayerFlowMultipliers:
    def test_parity_and_reason_labels(self) -> None:
        cfg = HullGuardConfig(
            solid_flow_mult=0.85,
            propagate_layers=2,
            attenuate_transition_bridges=True,
            preserve_top_backing_layer=True,
            enable_graduated_flow_decay=True,
        )
        stats = [
            _layer(0, total_solid_e=20.0),
            _layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            _layer(2, bridge_e=30.0, internal_bridge_e=30.0, total_solid_e=0.0),
            _layer(3, solid_infill_e=50.0, total_solid_e=50.0),
            _layer(4, solid_infill_e=50.0, total_solid_e=50.0),
            _layer(5, solid_infill_e=50.0, total_solid_e=50.0),
            _layer(6, solid_infill_e=1.0, total_solid_e=40.0, top_surface_e=39.0),
        ]
        mults, reasons = diagnose_layer_flow_multipliers(stats, cfg)
        assert mults == compute_layer_flow_multipliers(stats, cfg)
        assert mults == pytest.approx({2: 0.85, 3: 0.85, 4: 0.90})
        assert reasons == {
            2: "BRIDGE",
            3: "PRIMARY",
            4: "PROPAGATED",
            5: "PROTECTED_TOP_BACKING",
        }


class TestRead3mfSettings:
    def test_valid_missing_and_corrupted_3mf(self, tmp_path: Path) -> None:
        valid_3mf = tmp_path / "valid.3mf"
        _write_synthetic_3mf(
            valid_3mf,
            settings={
                "layer_height": "0.2",
                "infill_combination": "1",
                "sparse_infill_density": "15%",
                "unrelated_key": "ignored",
            },
        )
        extracted, warning = read_3mf_settings(valid_3mf)
        assert warning is None
        assert extracted == {
            "layer_height": "0.2",
            "infill_combination": "1",
            "sparse_infill_density": "15%",
        }

        no_cfg_3mf = tmp_path / "nocfg.3mf"
        _write_synthetic_3mf(no_cfg_3mf)
        extracted2, warning2 = read_3mf_settings(no_cfg_3mf)
        assert extracted2 == {}
        assert warning2 is not None and "not found" in warning2

        bad_json_3mf = tmp_path / "badjson.3mf"
        _write_synthetic_3mf(bad_json_3mf, raw_config=b"{not json")
        extracted3, warning3 = read_3mf_settings(bad_json_3mf)
        assert extracted3 == {}
        assert warning3 is not None and "parse" in warning3.lower()

        bad_zip_3mf = tmp_path / "badzip.3mf"
        bad_zip_3mf.write_bytes(b"not a zip archive")
        extracted4, warning4 = read_3mf_settings(bad_zip_3mf)
        assert extracted4 == {}
        assert warning4 is not None and "Invalid" in warning4


class TestInspectGcodeFile:
    @pytest.mark.parametrize("fixture_name", ["benchy_klipper.gcode", "benchy_bambu.gcode"])
    def test_read_only_immutability_and_e_delta_parity(
        self, tmp_path: Path, fixture_name: str
    ) -> None:
        target = tmp_path / fixture_name
        shutil.copyfile(FIXTURES_DIR / fixture_name, target)
        threemf = tmp_path / "model.3mf"
        _write_synthetic_3mf(threemf, settings={"layer_height": "0.2", "wall_loops": "3"})

        gcode_sha_before = hashlib.sha256(target.read_bytes()).hexdigest()
        threemf_sha_before = hashlib.sha256(threemf.read_bytes()).hexdigest()

        cfg = HullGuardConfig()
        report = inspect_gcode_file(target, cfg, threemf_path=threemf)

        assert hashlib.sha256(target.read_bytes()).hexdigest() == gcode_sha_before
        assert hashlib.sha256(threemf.read_bytes()).hexdigest() == threemf_sha_before
        assert [p for p in tmp_path.iterdir() if p.name.startswith(".hullguard_")] == []

        assert report.status == "ready"
        assert report.has_sentinel is False
        assert report.project_settings == {"layer_height": "0.2", "wall_loops": "3"}

        # Verify estimated E delta matches actual pipeline output within rounding tolerance
        with target.open("r", encoding="utf-8-sig", newline="") as fh:
            orig_stats, _ = analyze_stream(fh, cfg)
        res = process_gcode_file(target, cfg)
        assert res.status is PipelineStatus.APPLIED
        assert report.layers_flagged == res.layers_flagged
        with target.open("r", encoding="utf-8-sig", newline="") as fh:
            new_stats, _ = analyze_stream(fh, cfg)

        actual_delta = sum(
            (n.solid_infill_e - o.solid_infill_e) + (n.internal_bridge_e - o.internal_bridge_e)
            for o, n in zip(orig_stats, new_stats, strict=True)
        )
        assert report.estimated_total_e_delta == pytest.approx(actual_delta, abs=1e-3)

        # Inspecting already-processed file reports already_processed cleanly
        processed_report = inspect_gcode_file(target, cfg)
        assert processed_report.status == "already_processed"
        assert processed_report.has_sentinel is True
        assert processed_report.layers_analyzed == len(orig_stats)

    def test_skip_states_bgcode_m200_no_layers_and_disabled(self, tmp_path: Path) -> None:
        bgcode = tmp_path / "model.bgcode"
        bgcode.write_bytes(b"GCDE\x01\x00\x00\x00")
        assert inspect_gcode_file(bgcode, HullGuardConfig()).status == "skipped"

        m200 = tmp_path / "m200.gcode"
        m200.write_text("M200 D1.75\n;LAYER_CHANGE\nG1 X10 Y10 E1.0\n", encoding="utf-8")
        r_m200 = inspect_gcode_file(m200, HullGuardConfig())
        assert r_m200.status == "skipped"
        assert "M200" in r_m200.reason

        no_layers = tmp_path / "nolayers.gcode"
        no_layers.write_text("M83\nG1 X10 Y10 E1.0\n", encoding="utf-8")
        assert inspect_gcode_file(no_layers, HullGuardConfig()).status == "skipped"

        klipper = FIXTURES_DIR / "benchy_klipper.gcode"
        r_dis = inspect_gcode_file(klipper, HullGuardConfig(enabled=False))
        assert r_dis.status == "skipped"
        assert r_dis.layers_flagged == ()

        r_neutral = inspect_gcode_file(klipper, HullGuardConfig(solid_flow_mult=1.0))
        assert r_neutral.status == "skipped"
        assert r_neutral.reason == "Flow multiplier is 1.0 (no attenuation)"

    def test_format_table_and_all_layers(self) -> None:
        report = inspect_gcode_file(FIXTURES_DIR / "benchy_klipper.gcode", HullGuardConfig())
        compact = format_inspection_report(report, all_layers=False)
        full = format_inspection_report(report, all_layers=True)
        assert "PROTECTED_TOP_BACKING" in compact
        assert "PRIMARY" in compact
        assert "PROPAGATED" in compact
        assert "  ..." in compact
        assert "  ..." not in full
        assert "Layer  " in full

    def test_format_sanitizes_control_characters_and_preserves_unicode(self) -> None:
        report = InspectionReport(
            gcode_path="/tmp/café_日本語\x1b[31m\r\n\x7f\x9b.gcode",
            status="ready",
            reason="Ready to apply HullGuard mitigations",
            has_sentinel=False,
            line_ending="LF",
            layers_analyzed=0,
            layers_flagged=(),
            layers_protected=(),
            estimated_total_e_delta=0.0,
            layers=(),
            project_settings={
                "gcode_flavor": "klipper\x1b[31mINJECTED\x1b[0m",
                "sparse_infill_pattern": "gyroid\rSPOOFED_LINE",
                "layer_height": "0.2\nFAKE_LINE",
                "wall_loops\x7f": 3,
                "infill_combination": True,
                "top_shell_layers": ["5", "日本語\x9b31m"],
                "bottom_shell_layers": {"nested": "value"},
            },
            project_settings_warning=None,
        )
        formatted = format_inspection_report(report)
        for line in formatted.splitlines():
            assert all(not (0x00 <= ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F) for ch in line)

        assert "café_日本語\\x1b[31m\\x0d\\x0a\\x7f\\x9b.gcode" in formatted
        assert "gcode_flavor=klipper\\x1b[31mINJECTED\\x1b[0m" in formatted
        assert "sparse_infill_pattern=gyroid\\x0dSPOOFED_LINE" in formatted
        assert "layer_height=0.2\\x0aFAKE_LINE" in formatted
        assert "wall_loops\\x7f=3" in formatted
        assert "infill_combination=True" in formatted
        assert "日本語" in formatted
        assert "bottom_shell_layers={'nested': 'value'}" in formatted

        warning_report = InspectionReport(
            gcode_path="sample.gcode",
            status="skipped",
            reason="No layer markers found",
            has_sentinel=False,
            line_ending="LF",
            layers_analyzed=0,
            layers_flagged=(),
            layers_protected=(),
            estimated_total_e_delta=0.0,
            layers=(),
            project_settings={},
            project_settings_warning="Bad archive: evil\x1b[2J\r\n\x9b.3mf",
        )
        formatted_warning = format_inspection_report(warning_report)
        assert ".3mf warning: Bad archive: evil\\x1b[2J\\x0d\\x0a\\x9b.3mf" in formatted_warning
        for line in formatted_warning.splitlines():
            assert all(not (0x00 <= ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F) for ch in line)


class TestCliInspect:
    def test_cli_inspect_table_json_3mf_and_errors(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        threemf = tmp_path / "benchy.3mf"
        _write_synthetic_3mf(
            threemf,
            settings={"layer_height": "0.2", "infill_combination": "1"},
        )
        cfg_file = tmp_path / "cfg.json"
        cfg_file.write_text(json.dumps({"solid_flow_mult": 0.85}), encoding="utf-8")

        rc = cli_main(
            [
                "--inspect",
                "--in",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(threemf),
                "--config",
                str(cfg_file),
                "--json",
            ]
        )
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["status"] == "ready"
        assert payload["layers_flagged"] == [4, 5]
        assert payload["layers_protected"] == [3]
        assert payload["project_settings"]["infill_combination"] == "1"

        rc_text = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--all-layers",
            ]
        )
        assert rc_text == 0
        text_out = capsys.readouterr().out
        assert "PROTECTED_TOP_BACKING" in text_out

        # Missing .3mf exits with code 1
        assert (
            cli_main(
                [
                    "--inspect",
                    str(FIXTURES_DIR / "benchy_klipper.gcode"),
                    "--3mf",
                    str(tmp_path / "missing.3mf"),
                ]
            )
            == 1
        )

    @pytest.mark.parametrize(
        "bad_argv",
        [
            ["--inspect"],
            ["--inspect", "a.gcode", "--out", "b.gcode"],
            ["--inspect", "a.gcode", "--in-place"],
            ["--inspect", "a.gcode", "--verify-idempotent"],
            ["--inspect", "a.gcode", "--in", "b.gcode"],
            ["a.gcode", "--3mf", "m.3mf"],
            ["a.gcode", "--all-layers"],
            ["a.gcode", "--json"],
        ],
    )
    def test_invalid_inspect_cli_flags_exit_code_2(self, bad_argv: list[str]) -> None:
        assert cli_main(bad_argv) == 2

    def test_cli_inspect_sanitizes_3mf_control_chars_in_text_output(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        crafted_3mf = tmp_path / "crafted.3mf"
        _write_synthetic_3mf(
            crafted_3mf,
            settings={
                "gcode_flavor": "klipper\x1b[31mINJECTED_MARKER\x1b[0m",
                "sparse_infill_pattern": "gyroid\rSPOOFED_LINE",
                "layer_height": "0.2\nSPOOFED_NEWLINE",
                "wall_loops": "3\x9b31m",
                "sparse_infill_density": "15% — 日本語",
            },
        )

        rc = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(crafted_3mf),
            ]
        )
        assert rc == 0
        out = capsys.readouterr().out
        assert ".3mf settings:" in out
        assert "\x1b" not in out
        assert "\r" not in out
        assert "\x9b" not in out
        assert "\x7f" not in out
        assert "klipper\\x1b[31mINJECTED_MARKER\\x1b[0m" in out
        assert "gyroid\\x0dSPOOFED_LINE" in out
        assert "0.2\\x0aSPOOFED_NEWLINE" in out
        assert "3\\x9b31m" in out
        assert "15% — 日本語" in out
        for line in out.splitlines():
            assert all(not (0x00 <= ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F) for ch in line)

        # --json mode preserves structured values cleanly via JSON escaping
        rc_json = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(crafted_3mf),
                "--json",
            ]
        )
        assert rc_json == 0
        json_out = capsys.readouterr().out
        assert "\x1b" not in json_out
        payload = json.loads(json_out)
        assert payload["project_settings"]["gcode_flavor"] == (
            "klipper\x1b[31mINJECTED_MARKER\x1b[0m"
        )
        assert payload["project_settings"]["sparse_infill_pattern"] == "gyroid\rSPOOFED_LINE"


class TestInspectSinglePassPreflight:
    def test_utf8_bom_sentinel_and_crlf_detection_with_full_layers_analyzed(
        self, tmp_path: Path
    ) -> None:
        crlf_bom = tmp_path / "bom_crlf_processed.gcode"
        text = (
            "\ufeff; HULLGUARD_APPLIED v1.0.0 cfg=deadbeef\r\n"
            "M83\r\n"
            ";LAYER_CHANGE\r\n"
            ";Z:0.2\r\n"
            ";TYPE:Sparse infill\r\n"
            "G1 X10 Y10 E2.0 F3000\r\n"
            ";LAYER_CHANGE\r\n"
            ";Z:0.4\r\n"
            ";TYPE:Internal solid infill\r\n"
            "G1 X20 Y10 E20.0 F3000\r\n"
        )
        crlf_bom.write_bytes(text.encode("utf-8"))

        report = inspect_gcode_file(crlf_bom, HullGuardConfig())
        assert report.status == "already_processed"
        assert report.reason == "Already processed by HullGuard"
        assert report.has_sentinel is True
        assert report.line_ending == "CRLF"
        assert report.layers_analyzed == 2
        assert len(report.layers) == 2

    def test_inspect_gcode_file_opens_input_once_across_file_types(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        layerless = tmp_path / "layerless.gcode"
        layerless.write_text("M83\nG1 X10 Y10 E1.0\n", encoding="utf-8")

        processed = tmp_path / "processed.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_bambu.gcode", processed)
        assert process_gcode_file(processed, HullGuardConfig()).status is PipelineStatus.APPLIED

        m200 = tmp_path / "m200.gcode"
        m200.write_text("M200 D1.75\n;LAYER_CHANGE\nG1 X10 Y10 E1.0\n", encoding="utf-8")

        bgcode = tmp_path / "binary.bgcode"
        bgcode.write_bytes(b"GCDE\x01\x00\x00\x00payload")

        ready = FIXTURES_DIR / "benchy_bambu.gcode"
        orig_open = Path.open

        for target, expected_status in [
            (layerless, "skipped"),
            (processed, "already_processed"),
            (m200, "skipped"),
            (bgcode, "skipped"),
            (ready, "ready"),
        ]:
            open_count = 0

            def counting_open(
                self: Path, *args: object, _target: Path = target, **kwargs: object
            ) -> object:
                nonlocal open_count
                if self == _target:
                    open_count += 1
                return orig_open(self, *args, **kwargs)  # type: ignore[arg-type]

            monkeypatch.setattr(Path, "open", counting_open)
            report = inspect_gcode_file(target, HullGuardConfig())
            monkeypatch.setattr(Path, "open", orig_open)

            assert report.status == expected_status
            assert open_count == 1, f"Expected 1 open for {target.name}, got {open_count}"
