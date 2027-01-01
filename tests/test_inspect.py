"""Unit and CLI tests for HullGuard read-only diagnostic inspector (Issue #1)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import struct
import zipfile
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

import hullguard.inspector as inspector_module
from hullguard import (
    HullGuardConfig,
    InspectionReport,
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
from tests._helpers import (
    FIXTURES_DIR,
    count_path_opens,
    make_layer,
    make_skip_path_fixtures,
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


def _assert_3mf_warning(
    archive: Path,
    expected_warning: str,
    capsys: pytest.CaptureFixture[str],
    *,
    check_json: bool = False,
) -> None:
    extracted, warning = read_3mf_settings(archive)
    assert extracted == {}
    assert warning == expected_warning

    rc = cli_main(
        [
            "--inspect",
            str(FIXTURES_DIR / "benchy_klipper.gcode"),
            "--3mf",
            str(archive),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert f".3mf warning: {expected_warning}" in out

    if check_json:
        rc_json = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(archive),
                "--json",
            ]
        )
        assert rc_json == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["project_settings"] == {}
        assert payload["project_settings_warning"] == expected_warning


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
            make_layer(0, total_solid_e=20.0),
            make_layer(1, sparse_infill_e=5.0, total_solid_e=0.0),
            make_layer(2, bridge_e=30.0, internal_bridge_e=30.0, total_solid_e=0.0),
            make_layer(3, solid_infill_e=50.0, total_solid_e=50.0),
            make_layer(4, solid_infill_e=50.0, total_solid_e=50.0),
            make_layer(5, solid_infill_e=50.0, total_solid_e=50.0),
            make_layer(6, solid_infill_e=1.0, total_solid_e=40.0, top_surface_e=39.0),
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

    def test_corrupted_and_truncated_deflate_3mf_returns_warning_without_raising(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        corrupt_3mf = tmp_path / "corrupt_deflate.3mf"
        payload = b'{"layer_height":"0.2","gcode_flavor":"Klipper","wall_loops":"3"}' * 4
        with zipfile.ZipFile(
            corrupt_3mf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as zf:
            zf.writestr("Metadata/project_settings.config", payload)

        # Corrupt the compressed DEFLATE stream between local file header and central directory
        raw_zip = bytearray(corrupt_3mf.read_bytes())
        lfh_pos = raw_zip.find(b"PK\x03\x04")
        cdh_pos = raw_zip.find(b"PK\x01\x02")
        assert lfh_pos != -1 and cdh_pos != -1
        fname_len, extra_len = struct.unpack("<HH", raw_zip[lfh_pos + 26 : lfh_pos + 30])
        data_start = lfh_pos + 30 + fname_len + extra_len
        assert cdh_pos > data_start + 4
        for idx in range(data_start, cdh_pos):
            raw_zip[idx] ^= 0xFF
        corrupt_3mf.write_bytes(bytes(raw_zip))

        with zipfile.ZipFile(corrupt_3mf, "r") as zf, pytest.raises(zlib.error):
            zf.read("Metadata/project_settings.config")

        extracted, warning = read_3mf_settings(corrupt_3mf)
        assert extracted == {}
        assert warning == f"Invalid or corrupted .3mf zip archive: {corrupt_3mf.name}"

        rc = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(corrupt_3mf),
            ]
        )
        assert rc == 0
        out = capsys.readouterr().out
        assert f".3mf warning: Invalid or corrupted .3mf zip archive: {corrupt_3mf.name}" in out

        # Truncated DEFLATE stream raising EOFError (or zlib.error)
        eof_3mf = tmp_path / "truncated_eof.3mf"
        _write_synthetic_3mf(eof_3mf, settings={"gcode_flavor": "Klipper"})

        def _raise_eof(*args: object, **kwargs: object) -> io.BytesIO:
            raise EOFError("Compressed file ended before the end-of-stream marker was reached")

        monkeypatch.setattr(zipfile.ZipFile, "open", _raise_eof)
        extracted_eof, warning_eof = read_3mf_settings(eof_3mf)
        assert extracted_eof == {}
        assert warning_eof == f"Invalid or corrupted .3mf zip archive: {eof_3mf.name}"

        rc_eof = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(eof_3mf),
            ]
        )
        assert rc_eof == 0
        out_eof = capsys.readouterr().out
        assert f".3mf warning: Invalid or corrupted .3mf zip archive: {eof_3mf.name}" in out_eof

    def test_encrypted_3mf_entry_returns_warning_without_raising(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        encrypted_3mf = tmp_path / "encrypted.3mf"
        _write_synthetic_3mf(encrypted_3mf, settings={"gcode_flavor": "Klipper"})
        raw_enc = bytearray(encrypted_3mf.read_bytes())
        lfh_enc = raw_enc.find(b"PK\x03\x04")
        cdh_enc = raw_enc.find(b"PK\x01\x02")
        assert lfh_enc != -1 and cdh_enc != -1
        (lfh_flag,) = struct.unpack_from("<H", raw_enc, lfh_enc + 6)
        (cdh_flag,) = struct.unpack_from("<H", raw_enc, cdh_enc + 8)
        struct.pack_into("<H", raw_enc, lfh_enc + 6, lfh_flag | 0x0001)
        struct.pack_into("<H", raw_enc, cdh_enc + 8, cdh_flag | 0x0001)
        encrypted_3mf.write_bytes(bytes(raw_enc))

        with zipfile.ZipFile(encrypted_3mf, "r") as zf, pytest.raises(RuntimeError):
            zf.open("Metadata/project_settings.config", "r")

        _assert_3mf_warning(
            encrypted_3mf,
            f"Unsupported or encrypted .3mf zip entry: {encrypted_3mf.name}",
            capsys,
            check_json=True,
        )

    def test_unsupported_zip_extract_version_returns_warning_without_raising(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        version_3mf = tmp_path / "extract_version_70.3mf"
        _write_synthetic_3mf(version_3mf, settings={"gcode_flavor": "Klipper"})
        raw_zip = bytearray(version_3mf.read_bytes())
        cdh_pos = raw_zip.find(b"PK\x01\x02")
        assert cdh_pos != -1
        # Central directory extract_version is a 1-byte unsigned integer at offset +6 (70 = v7.0).
        raw_zip[cdh_pos + 6] = 70
        version_3mf.write_bytes(bytes(raw_zip))

        with pytest.raises(NotImplementedError):
            zipfile.ZipFile(version_3mf, "r")

        _assert_3mf_warning(
            version_3mf,
            f"Unsupported or encrypted .3mf zip entry: {version_3mf.name}",
            capsys,
            check_json=True,
        )

    @pytest.mark.parametrize(
        ("method_id", "compression"),
        [
            (zipfile.ZIP_BZIP2, zipfile.ZIP_BZIP2),
            (zipfile.ZIP_LZMA, zipfile.ZIP_LZMA),
            (93, getattr(zipfile, "ZIP_ZSTANDARD", None)),
            (99, None),
        ],
        ids=["bzip2", "lzma", "zstd", "method_99"],
    )
    def test_unsupported_compression_method_returns_warning_without_raising(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        method_id: int,
        compression: int | None,
    ) -> None:
        archive = tmp_path / f"unsupported_method_{method_id}.3mf"
        payload = b'{"layer_height":"0.2","gcode_flavor":"Klipper","wall_loops":"3"}' * 4
        if compression is not None:
            with zipfile.ZipFile(archive, "w", compression=compression) as zf:
                zf.writestr("Metadata/project_settings.config", payload)
        else:
            _write_synthetic_3mf(archive, settings={"gcode_flavor": "Klipper"})
            raw_zip = bytearray(archive.read_bytes())
            lfh_pos = raw_zip.find(b"PK\x03\x04")
            cdh_pos = raw_zip.find(b"PK\x01\x02")
            assert lfh_pos != -1 and cdh_pos != -1
            struct.pack_into("<H", raw_zip, lfh_pos + 8, method_id)
            struct.pack_into("<H", raw_zip, cdh_pos + 10, method_id)
            archive.write_bytes(bytes(raw_zip))

        with zipfile.ZipFile(archive, "r") as zf:
            assert zf.getinfo("Metadata/project_settings.config").compress_type == method_id
            if method_id == 99:
                with pytest.raises(NotImplementedError):
                    zf.open("Metadata/project_settings.config", "r")

        _assert_3mf_warning(
            archive,
            f"Unsupported or encrypted .3mf zip entry: {archive.name}",
            capsys,
            check_json=(method_id == 93),
        )

    def test_missing_and_unreadable_3mf_propagate_os_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        missing_3mf = tmp_path / "missing.3mf"
        with pytest.raises(FileNotFoundError):
            read_3mf_settings(missing_3mf)

        unreadable_3mf = tmp_path / "unreadable.3mf"
        _write_synthetic_3mf(unreadable_3mf, settings={"gcode_flavor": "Klipper"})

        def _raise_permission_error(*args: object, **kwargs: object) -> zipfile.ZipFile:
            raise PermissionError("Permission denied")

        monkeypatch.setattr(zipfile, "ZipFile", _raise_permission_error)
        with pytest.raises(PermissionError):
            read_3mf_settings(unreadable_3mf)

    def test_rejects_oversized_deflated_settings_entry(self, tmp_path: Path) -> None:
        oversized_3mf = tmp_path / "oversized.3mf"
        payload = b'{"gcode_flavor":"Klipper"' + (b" " * (25 * 1024 * 1024)) + b"}"
        with zipfile.ZipFile(
            oversized_3mf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as zf:
            zf.writestr("Metadata/project_settings.config", payload)

        extracted, warning = read_3mf_settings(oversized_3mf)
        assert extracted == {}
        assert warning is not None
        assert "exceeds maximum allowed size" in warning

    def test_rejects_forged_zipinfo_file_size(self, tmp_path: Path) -> None:
        forged_3mf = tmp_path / "forged_size.3mf"
        payload = b'{"gcode_flavor":"Klipper"' + (b" " * (11 * 1024 * 1024)) + b"}"
        with zipfile.ZipFile(
            forged_3mf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as zf:
            zf.writestr("Metadata/project_settings.config", payload)

        # Patch uncompressed size in both local file header and central directory header
        # to a small value so ZipInfo.file_size bypasses the metadata pre-check.
        raw_zip = bytearray(forged_3mf.read_bytes())
        actual_size_bytes = struct.pack("<I", len(payload))
        forged_size_bytes = struct.pack("<I", 16)
        lfh_pos = raw_zip.find(b"PK\x03\x04")
        cdh_pos = raw_zip.find(b"PK\x01\x02")
        assert lfh_pos != -1 and cdh_pos != -1
        assert raw_zip[lfh_pos + 22 : lfh_pos + 26] == actual_size_bytes
        assert raw_zip[cdh_pos + 24 : cdh_pos + 28] == actual_size_bytes
        raw_zip[lfh_pos + 22 : lfh_pos + 26] = forged_size_bytes
        raw_zip[cdh_pos + 24 : cdh_pos + 28] = forged_size_bytes
        forged_3mf.write_bytes(bytes(raw_zip))

        with zipfile.ZipFile(forged_3mf, "r") as zf:
            assert zf.getinfo("Metadata/project_settings.config").file_size == 16

        extracted, warning = read_3mf_settings(forged_3mf)
        assert extracted == {}
        assert warning is not None
        assert "exceeds maximum allowed size" in warning or "Invalid or corrupted" in warning

    def test_rejects_oversized_stream_when_zipinfo_file_size_underreports(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        small_3mf = tmp_path / "underreported.3mf"
        _write_synthetic_3mf(small_3mf, settings={"gcode_flavor": "Klipper"})

        limit = 64
        monkeypatch.setattr(inspector_module, "_MAX_3MF_SETTINGS_BYTES", limit)
        monkeypatch.setattr(
            zipfile.ZipFile,
            "open",
            lambda self, name, mode="r", pwd=None, *, force_zip64=False: io.BytesIO(
                b'{"gcode_flavor":"Klipper"' + (b" " * (limit * 2)) + b"}"
            ),
        )

        extracted, warning = read_3mf_settings(small_3mf)
        assert extracted == {}
        assert warning is not None
        assert "exceeds maximum allowed size" in warning

    def test_exact_size_limit_boundary(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base = b'{"gcode_flavor":"Klipper"}'
        limit = len(base) + 16
        monkeypatch.setattr(inspector_module, "_MAX_3MF_SETTINGS_BYTES", limit)

        exact_payload = b'{"gcode_flavor":"Klipper"' + (b" " * 16) + b"}"
        assert len(exact_payload) == limit
        exact_3mf = tmp_path / "exact.3mf"
        _write_synthetic_3mf(exact_3mf, raw_config=exact_payload)
        extracted, warning = read_3mf_settings(exact_3mf)
        assert warning is None
        assert extracted == {"gcode_flavor": "Klipper"}

        over_payload = b'{"gcode_flavor":"Klipper"' + (b" " * 17) + b"}"
        assert len(over_payload) == limit + 1
        over_3mf = tmp_path / "over.3mf"
        _write_synthetic_3mf(over_3mf, raw_config=over_payload)
        extracted_over, warning_over = read_3mf_settings(over_3mf)
        assert extracted_over == {}
        assert warning_over is not None
        assert "exceeds maximum allowed size" in warning_over

    @pytest.mark.parametrize(
        "label",
        ["nested_arrays", "nested_objects", "alternating_containers"],
    )
    def test_rejects_deeply_nested_json_without_recursion_error(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        label: str,
    ) -> None:
        if label == "nested_arrays":
            payload = (("[" * 200_000) + ("]" * 200_000)).encode("utf-8")
        elif label == "nested_objects":
            payload = (('{"a":' * 200_000) + "{}" + ("}" * 200_000)).encode("utf-8")
        else:
            payload = (('[{"a":' * 100_000) + "0" + ("}]" * 100_000)).encode("utf-8")

        with pytest.raises(RecursionError):
            json.loads(payload.decode("utf-8"))

        nested_3mf = tmp_path / f"{label}.3mf"
        with zipfile.ZipFile(nested_3mf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("Metadata/project_settings.config", payload)

        expected_warning = (
            "Unable to parse Metadata/project_settings.config: "
            "Malformed or excessively nested configuration JSON"
        )
        _assert_3mf_warning(nested_3mf, expected_warning, capsys, check_json=True)

        rc_text = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(nested_3mf),
            ]
        )
        assert rc_text == 0
        text_out = capsys.readouterr().out
        for line in text_out.splitlines():
            assert all(not (0x00 <= ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F) for ch in line)

    def test_handles_monkeypatched_recursion_error_deterministically(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        archive = tmp_path / "monkeypatched_recursion.3mf"
        _write_synthetic_3mf(archive, settings={"gcode_flavor": "Klipper"})

        def _raise_recursion_error(*args: object, **kwargs: object) -> object:
            raise RecursionError("Stack overflow (used 1234 kB)")

        monkeypatch.setattr(
            inspector_module,
            "json",
            SimpleNamespace(loads=_raise_recursion_error),
        )

        expected_warning = (
            "Unable to parse Metadata/project_settings.config: "
            "Malformed or excessively nested configuration JSON"
        )
        _assert_3mf_warning(archive, expected_warning, capsys, check_json=True)

    def test_rejects_oversized_integer_literal_value_error(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        oversized_int_payload = b'{"layer_height": ' + (b"9" * 5_000) + b"}"
        with pytest.raises(ValueError, match="Exceeds the limit"):
            json.loads(oversized_int_payload.decode("utf-8"))

        archive = tmp_path / "oversized_int.3mf"
        _write_synthetic_3mf(archive, raw_config=oversized_int_payload)

        extracted, warning = read_3mf_settings(archive)
        assert extracted == {}
        assert warning is not None
        assert warning.startswith("Unable to parse Metadata/project_settings.config:")
        assert "Exceeds the limit" in warning
        _assert_3mf_warning(archive, warning, capsys, check_json=True)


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

        # Already-processed file reports already_processed cleanly with zero pending deltas
        processed_report = inspect_gcode_file(target, cfg)
        assert processed_report.status == "already_processed"
        assert processed_report.has_sentinel is True
        assert processed_report.layers_analyzed == len(orig_stats)
        assert processed_report.layers_flagged == ()
        assert processed_report.layers_protected == ()
        assert processed_report.estimated_total_e_delta == 0.0
        assert all(
            row.flow_mult == 1.0 and row.status == "-" and row.estimated_e_delta == 0.0
            for row in processed_report.layers
        )

    def test_internal_bridge_exclusion_and_target_parity(self, tmp_path: Path) -> None:
        # 1. Excluding "Internal bridge" prevents flagging and excludes bridge E from delta
        target_excl = tmp_path / "excl_bridge.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target_excl)
        cfg_excl = HullGuardConfig(
            preserve_top_backing_layer=False,
            excluded_surface_types=("Top surface", "Bottom surface", "Internal bridge"),
        )
        report_excl = inspect_gcode_file(target_excl, cfg_excl)
        assert report_excl.layers_flagged == (4, 5)
        with target_excl.open("r", encoding="utf-8-sig", newline="") as fh:
            orig_excl, _ = analyze_stream(fh, cfg_excl)
        res_excl = process_gcode_file(target_excl, cfg_excl)
        assert res_excl.status is PipelineStatus.APPLIED
        assert report_excl.layers_flagged == res_excl.layers_flagged
        with target_excl.open("r", encoding="utf-8-sig", newline="") as fh:
            new_excl, _ = analyze_stream(fh, cfg_excl)
        actual_delta_excl = sum(
            n.solid_infill_e - o.solid_infill_e for o, n in zip(orig_excl, new_excl, strict=True)
        )
        assert report_excl.estimated_total_e_delta == pytest.approx(actual_delta_excl, abs=1e-3)

        # 2. Including "Internal bridge" in target_solid_types must not double-count E delta
        target_incl = tmp_path / "incl_bridge.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_klipper.gcode", target_incl)
        cfg_incl = HullGuardConfig(
            preserve_top_backing_layer=False,
            target_solid_types=("Internal solid infill", "Internal bridge"),
        )
        report_incl = inspect_gcode_file(target_incl, cfg_incl)
        assert report_incl.layers_flagged == (3, 4, 5)
        with target_incl.open("r", encoding="utf-8-sig", newline="") as fh:
            orig_incl, _ = analyze_stream(fh, cfg_incl)
        res_incl = process_gcode_file(target_incl, cfg_incl)
        assert res_incl.status is PipelineStatus.APPLIED
        assert report_incl.layers_flagged == res_incl.layers_flagged
        with target_incl.open("r", encoding="utf-8-sig", newline="") as fh:
            new_incl, _ = analyze_stream(fh, cfg_incl)
        actual_delta_incl = sum(
            n.solid_infill_e - o.solid_infill_e for o, n in zip(orig_incl, new_incl, strict=True)
        )
        assert report_incl.estimated_total_e_delta == pytest.approx(actual_delta_incl, abs=1e-3)

    def test_skip_states_bgcode_m200_no_layers_and_disabled(self, tmp_path: Path) -> None:
        bgcode = tmp_path / "model.bgcode"
        bgcode.write_bytes(b"GCDE\x01\x00\x00\x00")
        assert inspect_gcode_file(bgcode, HullGuardConfig()).status == "skipped"

        nul_file = tmp_path / "nul.gcode"
        nul_file.write_bytes(b"G1\x00X10")
        r_nul = inspect_gcode_file(nul_file, HullGuardConfig())
        assert r_nul.status == "skipped"
        assert "Binary G-code" in r_nul.reason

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

    def test_cli_inspect_rejects_oversized_3mf(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        oversized_3mf = tmp_path / "oversized.3mf"
        payload = b'{"gcode_flavor":"Klipper"' + (b" " * (25 * 1024 * 1024)) + b"}"
        with zipfile.ZipFile(
            oversized_3mf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as zf:
            zf.writestr("Metadata/project_settings.config", payload)

        rc_json = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(oversized_3mf),
                "--json",
            ]
        )
        assert rc_json == 0
        report = json.loads(capsys.readouterr().out)
        assert report["project_settings"] == {}
        assert report["project_settings_warning"] is not None
        assert "exceeds maximum allowed size" in report["project_settings_warning"]

        rc_text = cli_main(
            [
                "--inspect",
                str(FIXTURES_DIR / "benchy_klipper.gcode"),
                "--3mf",
                str(oversized_3mf),
            ]
        )
        assert rc_text == 0
        text_out = capsys.readouterr().out
        assert ".3mf warning:" in text_out
        assert "exceeds maximum allowed size" in text_out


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
        skip_fixtures = make_skip_path_fixtures(tmp_path)

        processed = tmp_path / "processed.gcode"
        shutil.copyfile(FIXTURES_DIR / "benchy_bambu.gcode", processed)
        assert process_gcode_file(processed, HullGuardConfig()).status is PipelineStatus.APPLIED

        ready = FIXTURES_DIR / "benchy_bambu.gcode"

        for target, expected_status in [
            (skip_fixtures.layerless, "skipped"),
            (processed, "already_processed"),
            (skip_fixtures.m200, "skipped"),
            (skip_fixtures.bgcode, "skipped"),
            (ready, "ready"),
        ]:
            with count_path_opens(monkeypatch, target) as opens:
                report = inspect_gcode_file(target, HullGuardConfig())

            assert report.status == expected_status
            assert opens.count == 1, f"Expected 1 open for {target.name}, got {opens.count}"
