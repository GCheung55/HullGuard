"""End-to-end pipeline, atomic I/O, CLI, and streaming memory tests (Slice 5)."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import tracemalloc
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from hullguard import HullGuardConfig, PipelineStatus, __version__, process_gcode_file
from hullguard.cli import main as cli_main
from tests._helpers import FIXTURES_DIR, count_path_opens, make_skip_path_fixtures


class TestProcessGcodeFileE2E:
    @pytest.mark.parametrize(
        ("fixture_name", "expected_flagged", "expected_scaled", "expected_g92"),
        [
            ("benchy_klipper.gcode", (4, 5), 4, 0),
            ("benchy_bambu.gcode", (2,), 2, 1),
        ],
    )
    def test_in_place_apply_and_idempotent_skip(
        self,
        tmp_path: Path,
        fixture_name: str,
        expected_flagged: tuple[int, ...],
        expected_scaled: int,
        expected_g92: int,
    ) -> None:
        target = tmp_path / fixture_name
        shutil.copyfile(FIXTURES_DIR / fixture_name, target)
        cfg = HullGuardConfig()

        first = process_gcode_file(target, cfg)
        assert first.status is PipelineStatus.APPLIED
        assert first.layers_flagged == expected_flagged
        assert first.moves_flow_scaled == expected_scaled
        assert first.g92_resyncs_emitted == expected_g92

        after_first = target.read_bytes()
        assert f"; HULLGUARD_APPLIED v{__version__} cfg={cfg.config_hash()}".encode() in after_first
        # Zero leftover sibling temp files
        assert [p for p in tmp_path.iterdir() if p.name.startswith(".hullguard_")] == []

        second = process_gcode_file(target, cfg)
        assert second.status is PipelineStatus.SKIPPED
        assert "Already processed" in second.reason
        assert target.read_bytes() == after_first

    def test_output_path_preserves_input_and_writes_output(self, tmp_path: Path) -> None:
        src = tmp_path / "in.gcode"
        out = tmp_path / "nested" / "out.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", src)
        orig_bytes = src.read_bytes()

        res = process_gcode_file(src, HullGuardConfig(), output_path=out)
        assert res.status is PipelineStatus.APPLIED
        assert src.read_bytes() == orig_bytes
        assert out.exists()

        res2 = process_gcode_file(out, HullGuardConfig())
        assert res2.status is PipelineStatus.SKIPPED

    def test_preflight_and_no_change_skips(self, tmp_path: Path) -> None:
        # 1. Disabled config skips in-place and copies verbatim in output_path mode
        src = tmp_path / "klipper.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", src)
        orig_bytes = src.read_bytes()
        out_copy = tmp_path / "disabled_out.gcode"

        res_disabled = process_gcode_file(src, HullGuardConfig(enabled=False))
        assert res_disabled.status is PipelineStatus.SKIPPED
        assert src.read_bytes() == orig_bytes

        res_disabled_out = process_gcode_file(
            src, HullGuardConfig(enabled=False), output_path=out_copy
        )
        assert res_disabled_out.status is PipelineStatus.SKIPPED
        assert out_copy.read_bytes() == orig_bytes

        # 2. Binary .bgcode magic header and NUL bytes
        bgcode = tmp_path / "part.bgcode"
        bgcode.write_bytes(b"GCDE\x01\x00\x00\x00binarypayload")
        assert process_gcode_file(bgcode, HullGuardConfig()).status is PipelineStatus.SKIPPED

        nul_file = tmp_path / "nul.gcode"
        nul_file.write_bytes(b"G1\x00X10")
        assert process_gcode_file(nul_file, HullGuardConfig()).status is PipelineStatus.SKIPPED

        # 3. Volumetric M200 D1.75
        vol = tmp_path / "vol.gcode"
        vol.write_text("M200 D1.75\n;LAYER_CHANGE\nG1 X10 Y10 E1.0\n", encoding="utf-8")
        res_vol = process_gcode_file(vol, HullGuardConfig())
        assert res_vol.status is PipelineStatus.SKIPPED
        assert "M200" in res_vol.reason

        # 4. No layer markers
        no_layers = tmp_path / "nolayers.gcode"
        no_layers.write_text("M83\nG1 X10 Y10 E1.0\n", encoding="utf-8")
        assert process_gcode_file(no_layers, HullGuardConfig()).status is PipelineStatus.SKIPPED

        # 5. Zero transition layers -> untouched
        uniform = tmp_path / "uniform.gcode"
        uniform_txt = (
            "M83\n;LAYER_CHANGE\n;TYPE:Outer wall\nG1 X10 Y10 E1.0 F3000\n"
            ";LAYER_CHANGE\n;TYPE:Sparse infill\nG1 X20 Y10 E2.0\n"
        )
        uniform.write_text(uniform_txt, encoding="utf-8")
        res_u = process_gcode_file(uniform, HullGuardConfig())
        assert res_u.status is PipelineStatus.SKIPPED
        assert uniform.read_text(encoding="utf-8") == uniform_txt

        # 6. Neutral flow multiplier (mult == 1.0) -> skips even with deck jump
        res_noop = process_gcode_file(src, HullGuardConfig(solid_flow_mult=1.0))
        assert res_noop.status is PipelineStatus.SKIPPED
        assert src.read_bytes() == orig_bytes

        # 7. UTF-8 BOM + existing sentinel -> skipped
        bom_sent = tmp_path / "bom_sent.gcode"
        bom_sent.write_bytes(
            "\ufeff; generated\n; HULLGUARD_APPLIED v1.0.0 cfg=00000000\n;LAYER_CHANGE\n".encode(
                "utf-8"
            )
        )
        assert process_gcode_file(bom_sent, HullGuardConfig()).status is PipelineStatus.SKIPPED

    def test_error_handling_leaves_original_intact_and_cleans_temp_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bad_num = tmp_path / "bad_num.gcode"
        bad_bytes = b"M83\n;LAYER_CHANGE\n;TYPE:Internal solid infill\nG1 X10 Y10 Eabc\n"
        bad_num.write_bytes(bad_bytes)
        with pytest.raises(ValueError):
            process_gcode_file(bad_num, HullGuardConfig())
        assert bad_num.read_bytes() == bad_bytes
        assert [p for p in tmp_path.iterdir() if p.name.startswith(".hullguard_")] == []

        bad_utf8 = tmp_path / "bad_utf8.gcode"
        bad_utf8_bytes = b"M83\n;LAYER_CHANGE\n\xff\xfe\xfd\n"
        bad_utf8.write_bytes(bad_utf8_bytes)
        with pytest.raises(UnicodeDecodeError):
            process_gcode_file(bad_utf8, HullGuardConfig())
        assert bad_utf8.read_bytes() == bad_utf8_bytes

        # Verbatim atomic copy failure cleans up temp file and leaves no partial output
        src = tmp_path / "verbatim_src.gcode"
        src.write_text("M83\nG1 X10 Y10 E1.0\n", encoding="utf-8")
        out_dir = tmp_path / "verbatim_out_dir"
        dst = out_dir / "out.gcode"

        def _fail_copy(*args: object, **kwargs: object) -> None:
            raise OSError("simulated disk full during verbatim copy")

        monkeypatch.setattr(shutil, "copyfileobj", _fail_copy)
        with pytest.raises(OSError, match="simulated disk full"):
            process_gcode_file(src, HullGuardConfig(enabled=False), output_path=dst)
        assert not dst.exists()
        assert [p for p in out_dir.iterdir() if p.name.startswith(".hullguard_")] == []

    def test_crlf_line_endings_preserved_end_to_end(self, tmp_path: Path) -> None:
        crlf_file = tmp_path / "crlf.gcode"
        text = (FIXTURES_DIR / "benchy_klipper.gcode").read_text(encoding="utf-8")
        crlf_file.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))

        res = process_gcode_file(crlf_file, HullGuardConfig())
        assert res.status is PipelineStatus.APPLIED
        raw = crlf_file.read_bytes()
        assert b"\r\n" in raw
        assert b"\n" not in raw.replace(b"\r\n", b"")

    def test_pass2_writes_via_underlying_file_writelines(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "benchy_klipper.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)

        counts = {
            "wrapper_write": 0,
            "wrapper_writelines": 0,
            "file_write": 0,
            "file_writelines": 0,
        }
        orig_ntf = tempfile.NamedTemporaryFile

        class _SpyUnderlyingFile:
            def __init__(self, real_file: Any) -> None:
                self._real_file = real_file

            def write(self, data: str) -> int:
                counts["file_write"] += 1
                return int(self._real_file.write(data))

            def writelines(self, lines: Iterable[str]) -> None:
                counts["file_writelines"] += 1
                self._real_file.writelines(lines)

            def __getattr__(self, name: str) -> Any:
                return getattr(self._real_file, name)

        class _SpyNamedTemporaryFile:
            def __init__(self, real_ntf: Any) -> None:
                self._real_ntf = real_ntf
                self.name = real_ntf.name
                self.file = _SpyUnderlyingFile(real_ntf.file)

            def write(self, data: str) -> int:
                counts["wrapper_write"] += 1
                return int(self._real_ntf.write(data))

            def writelines(self, lines: Iterable[str]) -> None:
                counts["wrapper_writelines"] += 1
                self._real_ntf.writelines(lines)

            def __enter__(self) -> _SpyNamedTemporaryFile:
                self._real_ntf.__enter__()
                return self

            def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
                return self._real_ntf.__exit__(exc_type, exc, tb)

        def _spy_ntf(*args: Any, **kwargs: Any) -> _SpyNamedTemporaryFile:
            return _SpyNamedTemporaryFile(orig_ntf(*args, **kwargs))

        monkeypatch.setattr(tempfile, "NamedTemporaryFile", _spy_ntf)

        res = process_gcode_file(target, HullGuardConfig())
        assert res.status is PipelineStatus.APPLIED
        assert res.layers_flagged == (4, 5)
        assert res.moves_flow_scaled == 4
        assert counts == {
            "wrapper_write": 0,
            "wrapper_writelines": 0,
            "file_write": 0,
            "file_writelines": 1,
        }

    @pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits only apply on POSIX")
    @pytest.mark.parametrize("file_mode", [0o644, 0o640])
    def test_preserves_posix_permissions_and_applies_umask_on_new_out(
        self, tmp_path: Path, file_mode: int
    ) -> None:
        in_place = tmp_path / "inplace.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", in_place)
        os.chmod(in_place, file_mode)

        res = process_gcode_file(in_place, HullGuardConfig())
        assert res.status is PipelineStatus.APPLIED
        assert stat.S_IMODE(in_place.stat().st_mode) == file_mode

        new_out = tmp_path / "new_out.gcode"
        cur_umask = os.umask(0o022)
        os.umask(cur_umask)
        res_out = process_gcode_file(in_place, HullGuardConfig(), output_path=new_out)
        assert res_out.status is PipelineStatus.SKIPPED
        assert stat.S_IMODE(new_out.stat().st_mode) == (0o666 & ~cur_umask)

    def test_in_place_rewrite_preserves_symlink_and_updates_target(self, tmp_path: Path) -> None:
        real_dir = tmp_path / "real"
        real_dir.mkdir()
        target = real_dir / "target.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
        if os.name == "posix":
            os.chmod(target, 0o644)

        link = tmp_path / "link.gcode"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            pytest.skip("Symlink creation unsupported in this environment")

        res = process_gcode_file(link, HullGuardConfig())
        assert res.status is PipelineStatus.APPLIED
        assert link.is_symlink()
        assert link.resolve() == target.resolve()
        assert "; HULLGUARD_APPLIED" in target.read_text(encoding="utf-8")
        if os.name == "posix":
            assert stat.S_IMODE(target.stat().st_mode) == 0o644


class TestCli:
    def test_positional_in_place_mode(self, tmp_path: Path) -> None:
        target = tmp_path / "pos.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
        rc = cli_main([str(target), "--verify-idempotent"])
        assert rc == 0
        assert process_gcode_file(target, HullGuardConfig()).status is PipelineStatus.SKIPPED

    def test_in_out_verify_idempotent_for_applied_and_skipped(self, tmp_path: Path) -> None:
        out1 = tmp_path / "out_applied.gcode"
        rc1 = cli_main(
            [
                "--in",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--out",
                str(out1),
                "--verify-idempotent",
            ]
        )
        assert rc1 == 0
        assert out1.exists()

        # Skipped input copied to --out and verified idempotent
        skipped_in = tmp_path / "plain.gcode"
        skipped_in.write_text("M83\nG1 X10 Y10 E1.0\n", encoding="utf-8")
        out2 = tmp_path / "out_skipped.gcode"
        rc2 = cli_main(["--in", str(skipped_in), "--out", str(out2), "--verify-idempotent"])
        assert rc2 == 0
        assert out2.read_text(encoding="utf-8") == "M83\nG1 X10 Y10 E1.0\n"

    def test_config_and_cli_overrides_via_subprocess(self, tmp_path: Path) -> None:
        target = tmp_path / "cli_sub.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
        cfg_file = tmp_path / "cfg.json"
        cfg_file.write_text(json.dumps({"propagate_layers": 0}), encoding="utf-8")

        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "hullguard.cli",
                "--in",
                str(target),
                "--in-place",
                "--config",
                str(cfg_file),
                "--solid-flow-mult",
                "0.90",
                "--verify-idempotent",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0
        assert "applied" in proc.stdout
        assert "flagged=[4]" in proc.stdout
        assert "scaled=2" in proc.stdout

    def test_config_with_utf8_bom_succeeds(self, tmp_path: Path) -> None:
        out = tmp_path / "bom_out.gcode"
        cfg_bom = tmp_path / "cfg_bom.json"
        cfg_bom.write_bytes(("\ufeff" + json.dumps({"propagate_layers": 0})).encode("utf-8"))

        rc = cli_main(
            [
                "--in",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--out",
                str(out),
                "--config",
                str(cfg_bom),
                "--verify-idempotent",
            ]
        )
        assert rc == 0
        assert out.exists()

    @pytest.mark.parametrize(
        "bad_argv",
        [
            [],
            ["file.gcode", "--in-place"],
            ["file.gcode", "--in", "a.gcode", "--out", "b.gcode"],
            ["--in", "a.gcode"],
            ["--in", "a.gcode", "--out", "b.gcode", "--in-place"],
            ["--out", "b.gcode"],
        ],
    )
    def test_invalid_cli_flags_return_exit_code_2(self, bad_argv: list[str]) -> None:
        assert cli_main(bad_argv) == 2

    def test_runtime_errors_return_exit_code_1(self, tmp_path: Path) -> None:
        assert cli_main([str(tmp_path / "missing.gcode")]) == 1

        bad_cfg = tmp_path / "bad_cfg.json"
        bad_cfg.write_text("[]", encoding="utf-8")
        target = tmp_path / "ok.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
        assert cli_main(["--in", str(target), "--in-place", "--config", str(bad_cfg)]) == 1

        bad_gcode = tmp_path / "bad.gcode"
        bad_gcode.write_text("M83\n;LAYER_CHANGE\nG1 X10 Ebad\n", encoding="utf-8")
        assert cli_main([str(bad_gcode)]) == 1

    def test_cli_migrates_legacy_config_with_stderr_notice(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # 1. Legacy v0.0.2/v0.0.3 config succeeds and prints deprecation notice to stderr
        out_applied = tmp_path / "legacy_applied.gcode"
        legacy_cfg = tmp_path / "legacy_cfg.json"
        legacy_cfg.write_text(
            json.dumps(
                {
                    "enable_flow_attenuation": True,
                    "enable_speed_smoothing": True,
                    "propagate_layers": 0,
                }
            ),
            encoding="utf-8",
        )
        rc_ok = cli_main(
            [
                "--in",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--out",
                str(out_applied),
                "--config",
                str(legacy_cfg),
            ]
        )
        assert rc_ok == 0
        captured_ok = capsys.readouterr()
        assert "applied" in captured_ok.out
        assert "deprecation notice" in captured_ok.err
        assert "enable_flow_attenuation" in captured_ok.err
        assert "enable_speed_smoothing" in captured_ok.err

        # 2. Legacy enable_flow_attenuation=False folds into enabled=False and skips
        out_skipped = tmp_path / "legacy_skipped.gcode"
        legacy_off_cfg = tmp_path / "legacy_off.json"
        legacy_off_cfg.write_text(
            json.dumps({"enabled": True, "enable_flow_attenuation": False}),
            encoding="utf-8",
        )
        rc_skip = cli_main(
            [
                "--in",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--out",
                str(out_skipped),
                "--config",
                str(legacy_off_cfg),
            ]
        )
        assert rc_skip == 0
        captured_skip = capsys.readouterr()
        assert "skipped" in captured_skip.out
        assert "enable_flow_attenuation=false -> enabled=false" in captured_skip.err
        assert out_skipped.read_bytes() == (FIXTURES_DIR / "benchy_klipper.gcode").read_bytes()

        # 3. Legacy enabled=false + enable_flow_attenuation=false omits redundant fold suffix
        out_already_off = tmp_path / "legacy_already_off.gcode"
        legacy_already_off_cfg = tmp_path / "legacy_already_off_cfg.json"
        legacy_already_off_cfg.write_text(
            json.dumps({"enabled": False, "enable_flow_attenuation": False}),
            encoding="utf-8",
        )
        rc_already_off = cli_main(
            [
                "--in",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--out",
                str(out_already_off),
                "--config",
                str(legacy_already_off_cfg),
            ]
        )
        assert rc_already_off == 0
        captured_already_off = capsys.readouterr()
        assert "skipped" in captured_already_off.out
        assert (
            "ignored deprecated config key(s): enable_flow_attenuation" in captured_already_off.err
        )
        assert "folded enable_flow_attenuation=false -> enabled=false" not in (
            captured_already_off.err
        )

        # 4. Unrecognized key fails closed with exit code 1
        unknown_cfg = tmp_path / "unknown_cfg.json"
        unknown_cfg.write_text(
            json.dumps({"enable_speed_smoothing": False, "unknown_key": 1}),
            encoding="utf-8",
        )
        rc_err = cli_main(
            [
                "--in",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--out",
                str(tmp_path / "unused.gcode"),
                "--config",
                str(unknown_cfg),
            ]
        )
        assert rc_err == 1

    def test_cli_recursion_error_on_nested_json_returns_exit_code_1(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        target = tmp_path / "input.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)
        out = tmp_path / "unused_out.gcode"
        cfg_file = tmp_path / "nested.json"
        cfg_file.write_text("{}", encoding="utf-8")

        def _raise_recursion(*_args: Any, **_kwargs: Any) -> Any:
            raise RecursionError("maximum recursion depth exceeded")

        monkeypatch.setattr(json, "loads", _raise_recursion)

        rc = cli_main(["--in", str(target), "--out", str(out), "--config", str(cfg_file)])
        assert rc == 1
        captured = capsys.readouterr()
        assert "hullguard error:" in captured.err
        assert "Malformed or excessively nested configuration JSON" in captured.err
        assert not out.exists()

    @pytest.mark.parametrize(
        "oversized_value",
        [
            pytest.param(10**309, id="10**309"),
            pytest.param(-(10**309), id="-10**309"),
        ],
    )
    def test_cli_oversized_integer_in_config_returns_clean_error(
        self,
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
        assert (
            captured.err.strip()
            == "hullguard error: solid_flow_mult must be finite and within [0.75, 1.0]"
        )

    def test_cli_non_finite_solid_flow_mult_flag_returns_clean_error(
        self,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        rc = cli_main(
            [
                "--solid-flow-mult",
                "1e400",
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
            ]
        )
        captured = capsys.readouterr()
        assert rc == 1
        assert captured.out == ""
        assert captured.err.strip() == "hullguard error: solid_flow_mult must be finite, got inf"


class TestStreamingMemory:
    def test_streaming_memory_under_50mb_ceiling(self, tmp_path: Path) -> None:
        large_file = tmp_path / "large.gcode"
        with large_file.open("w", encoding="utf-8") as fh:
            fh.write("M83\nG92 E0\n")
            # Layer 0..19 sparse, Layer 20..21 solid transition, 15,000+ lines total
            for layer in range(25):
                fh.write(f";LAYER_CHANGE\n;Z:{(layer + 1) * 0.2:.2f}\n;HEIGHT:0.2\n")
                ftype = "Internal solid infill" if layer >= 20 else "Sparse infill"
                fh.write(f";TYPE:{ftype}\n")
                for step in range(600):
                    fh.write(f"G1 X{(step % 50) + 1:.1f} Y{(step // 50) + 1:.1f} E0.10000 F4200\n")

        tracemalloc.start()
        try:
            res = process_gcode_file(large_file, HullGuardConfig())
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        assert res.status is PipelineStatus.APPLIED
        assert res.layers_flagged == (20, 21, 22)
        assert peak < 50 * 1024 * 1024


class TestSinglePassPreflight:
    def test_sentinel_takes_precedence_over_m200_before_layer_zero(self, tmp_path: Path) -> None:
        gcode = tmp_path / "m200_then_sentinel.gcode"
        gcode.write_text(
            (
                "M200 D1.75\n"
                "; HULLGUARD_APPLIED v1.0.0 cfg=00000000\n"
                ";LAYER_CHANGE\n"
                ";TYPE:Internal solid infill\n"
                "G1 X10 Y10 E1.0\n"
            ),
            encoding="utf-8",
        )
        res = process_gcode_file(gcode, HullGuardConfig())
        assert res.status is PipelineStatus.SKIPPED
        assert res.reason == "Already processed by HullGuard"

    def test_utf8_bom_on_sentinel_line_zero(self, tmp_path: Path) -> None:
        gcode = tmp_path / "bom_line0_sentinel.gcode"
        payload = "\ufeff; HULLGUARD_APPLIED v1.0.0 cfg=00000000\n;LAYER_CHANGE\nG1 X10 Y10 E1.0\n"
        gcode.write_bytes(payload.encode("utf-8"))
        res = process_gcode_file(gcode, HullGuardConfig())
        assert res.status is PipelineStatus.SKIPPED
        assert res.reason == "Already processed by HullGuard"

    def test_process_gcode_file_opens_input_once_on_layerless_and_skipped_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        skip_fixtures = make_skip_path_fixtures(tmp_path)

        sentinel = tmp_path / "sentinel.gcode"
        sentinel.write_text(
            "; header\n; HULLGUARD_APPLIED v1.0.0 cfg=00000000\n;LAYER_CHANGE\nG1 X10 Y10 E1.0\n",
            encoding="utf-8",
        )

        no_transition = tmp_path / "no_transition.gcode"
        no_transition.write_text(
            "M83\n;LAYER_CHANGE\n;TYPE:Outer wall\nG1 X10 Y10 E1.0\n",
            encoding="utf-8",
        )

        for target, expected_reason in [
            (skip_fixtures.layerless, "No layer markers found"),
            (sentinel, "Already processed by HullGuard"),
            (skip_fixtures.m200, "Volumetric extrusion (M200) is unsupported"),
            (skip_fixtures.bgcode, "Binary G-code (.bgcode) is unsupported"),
            (no_transition, "No transition layers required"),
        ]:
            with count_path_opens(monkeypatch, target) as opens:
                res = process_gcode_file(target, HullGuardConfig())

            assert res.status is PipelineStatus.SKIPPED
            assert res.reason == expected_reason
            assert opens.count == 1, f"Expected 1 open for {target.name}, got {opens.count}"

    def test_process_gcode_file_passes_assume_validated_true(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import hullguard.pipeline as pipeline_mod

        seen_kwargs: list[dict[str, Any]] = []
        orig_rewrite = pipeline_mod.rewrite_stream

        def spy_rewrite(*args: Any, **kwargs: Any) -> Any:
            seen_kwargs.append(dict(kwargs))
            return orig_rewrite(*args, **kwargs)

        monkeypatch.setattr(pipeline_mod, "rewrite_stream", spy_rewrite)

        target = tmp_path / "benchy_klipper.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target)

        res = process_gcode_file(target, HullGuardConfig())
        assert res.status is PipelineStatus.APPLIED
        assert len(seen_kwargs) == 1
        assert seen_kwargs[0].get("assume_validated") is True

    @pytest.mark.parametrize(
        "weird_move",
        [
            "  G1 X20 Y0\vE70.0\n",
            "  G1 X20 Y0\fE70.0\n",
            "  G1 X20 Y0\u00a0E70.0\n",
            "G1\tX20\tY0\vE70.0\n",
            "G1\tX20\tY0\u00a0E70.0\n",
            "G1 X20 Y0\vE70.0*42\n",
        ],
    )
    def test_non_space_tab_whitespace_before_e_offset_propagate_e2e(
        self, tmp_path: Path, weird_move: str
    ) -> None:
        from hullguard.analyzer import analyze_file_pass1
        from hullguard.rewriter import rewrite_stream
        from hullguard.solver import compute_layer_flow_multipliers

        gcode_text = (
            "; HEADER_BLOCK_END\n"
            "M82\n"
            "G92 E0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Sparse infill\n"
            "G1 X10 Y0 E10.0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Internal solid infill\n"
            "G1 X20 Y0 E60.0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Outer wall\n"
            f"{weird_move}"
        )
        src = tmp_path / "weird_ws_offset.gcode"
        out = tmp_path / "weird_ws_offset_out.gcode"
        src.write_bytes(gcode_text.encode("utf-8"))

        cfg = HullGuardConfig(m82_resync_mode="offset_propagate", solid_flow_mult=0.90)
        analysis = analyze_file_pass1(src, cfg, stop_on_sentinel=True)
        mults = compute_layer_flow_multipliers(analysis.stats, cfg)
        with src.open("r", encoding="utf-8-sig", newline="") as src_fh:
            expected = "".join(
                rewrite_stream(
                    src_fh,
                    analysis.stats,
                    mults,
                    cfg,
                    version=__version__,
                    line_ending=analysis.line_ending,
                    assume_validated=False,
                )
            )

        res = process_gcode_file(src, cfg, output_path=out)
        assert res.status is PipelineStatus.APPLIED
        actual = out.read_bytes().decode("utf-8")
        assert actual == expected
        assert "E65.00000" in actual
        assert "E70.0" not in actual

    def test_non_space_tab_whitespace_before_e_local_g92_wipe_and_layer_change_e2e(
        self, tmp_path: Path
    ) -> None:
        from hullguard.analyzer import analyze_file_pass1
        from hullguard.rewriter import rewrite_stream
        from hullguard.solver import compute_layer_flow_multipliers

        cfg = HullGuardConfig(m82_resync_mode="local_g92", solid_flow_mult=0.90)

        # Case 1: inside ;WIPE_START..;WIPE_END on flagged layer
        wipe_text = (
            "; HEADER_BLOCK_END\n"
            "M82\n"
            "G92 E0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Sparse infill\n"
            "G1 X10 Y0 E10.0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Internal solid infill\n"
            "G1 X20 Y0 E60.0\n"
            ";WIPE_START\n"
            "  G1 X21 Y0\vE61.0\n"
            ";WIPE_END\n"
            ";TYPE:Outer wall\n"
            "G1 X30 Y0 E65.0\n"
        )
        wipe_src = tmp_path / "wipe_ws.gcode"
        wipe_out = tmp_path / "wipe_ws_out.gcode"
        wipe_src.write_bytes(wipe_text.encode("utf-8"))

        analysis1 = analyze_file_pass1(wipe_src, cfg, stop_on_sentinel=True)
        mults1 = compute_layer_flow_multipliers(analysis1.stats, cfg)
        with wipe_src.open("r", encoding="utf-8-sig", newline="") as src_fh:
            expected1 = "".join(
                rewrite_stream(
                    src_fh,
                    analysis1.stats,
                    mults1,
                    cfg,
                    version=__version__,
                    line_ending=analysis1.line_ending,
                    assume_validated=False,
                )
            )
        res1 = process_gcode_file(wipe_src, cfg, output_path=wipe_out)
        assert res1.status is PipelineStatus.APPLIED
        actual1 = wipe_out.read_bytes().decode("utf-8")
        assert actual1 == expected1
        assert "G92 E61.00000\n" in actual1
        assert "G92 E60.00000\n" not in actual1

        # Case 2: stale state.in_e across layer change
        layer_text = (
            "; HEADER_BLOCK_END\n"
            "M82\n"
            "G92 E0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Sparse infill\n"
            "G1 X10 Y0 E5.0\n"
            "  G1 X15 Y0\vE10.0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Internal solid infill\n"
            "G1 X25 Y0 E30.0\n"
            ";LAYER_CHANGE\n"
            ";TYPE:Outer wall\n"
            "G1 X30 Y0 E32.0\n"
        )
        layer_src = tmp_path / "layer_ws.gcode"
        layer_out = tmp_path / "layer_ws_out.gcode"
        layer_src.write_bytes(layer_text.encode("utf-8"))

        analysis2 = analyze_file_pass1(layer_src, cfg, stop_on_sentinel=True)
        mults2 = compute_layer_flow_multipliers(analysis2.stats, cfg)
        with layer_src.open("r", encoding="utf-8-sig", newline="") as src_fh:
            expected2 = "".join(
                rewrite_stream(
                    src_fh,
                    analysis2.stats,
                    mults2,
                    cfg,
                    version=__version__,
                    line_ending=analysis2.line_ending,
                    assume_validated=False,
                )
            )
        res2 = process_gcode_file(layer_src, cfg, output_path=layer_out)
        assert res2.status is PipelineStatus.APPLIED
        actual2 = layer_out.read_bytes().decode("utf-8")
        assert actual2 == expected2
        assert "G1 X25 Y0 E28.00000\n" in actual2
