"""Unit and CLI tests for scripts/preview_config_ui.py (Issue #4)."""

from __future__ import annotations

import importlib.util
import json
import sys
import webbrowser
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PREVIEW_SCRIPT = REPO_ROOT / "scripts" / "preview_config_ui.py"


def _load_preview_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("hullguard_preview_script", PREVIEW_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_preview_opens_browser_by_default_and_respects_no_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    preview = _load_preview_module()
    opened_urls: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened_urls.append(url) or True)

    out_file = tmp_path / "nested" / "preview.html"
    rc = preview.main(["--out", str(out_file)])
    assert rc == 0
    assert out_file.is_file()
    content = out_file.read_text(encoding="utf-8")
    assert "hullguard-schema" in content
    assert "http://" not in content.lower()
    assert "https://" not in content.lower()
    assert capsys.readouterr().out.strip() == str(out_file)
    assert opened_urls == [out_file.resolve().as_uri()]

    # --no-open skips webbrowser.open
    opened_urls.clear()
    out_file_2 = tmp_path / "preview_no_open.html"
    rc2 = preview.main(["--out", str(out_file_2), "--no-open"])
    assert rc2 == 0
    assert out_file_2.is_file()
    assert opened_urls == []


def test_preview_default_temp_file_creation_with_no_open(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    preview = _load_preview_module()
    monkeypatch.setattr(webbrowser, "open", lambda _url: AssertionError("should not open"))

    rc = preview.main(["--no-open"])
    assert rc == 0
    rendered_path = Path(capsys.readouterr().out.strip())
    try:
        assert rendered_path.is_file()
        assert rendered_path.suffix == ".html"
        assert "hullguard-schema" in rendered_path.read_text(encoding="utf-8")
    finally:
        rendered_path.unlink(missing_ok=True)


def test_preview_config_file_inline_json_and_escaping(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    preview = _load_preview_module()
    monkeypatch.setattr(webbrowser, "open", lambda _url: True)

    # 1. File path with UTF-8 BOM + legacy keys + </script>& injection attempt
    cfg_file = tmp_path / "legacy.json"
    cfg_file.write_bytes(
        (
            "\ufeff"
            + json.dumps(
                {
                    "enable_speed_smoothing": False,
                    "enable_flow_attenuation": False,
                    "solid_flow_mult": 0.50,
                    "note": "</script>&<tag>",
                }
            )
        ).encode("utf-8")
    )
    out_from_file = tmp_path / "from_file.html"
    assert preview.main(["--config", str(cfg_file), "--out", str(out_from_file), "--no-open"]) == 0
    html_file = out_from_file.read_text(encoding="utf-8")
    assert "window.__HULLGUARD_PREVIEW_CONFIG__ =" in html_file
    assert "\\u003c/script\\u003e\\u0026\\u003ctag\\u003e" in html_file
    assert "</script>&" not in html_file

    # 2. Inline JSON string
    out_inline = tmp_path / "inline.html"
    rc_inline = preview.main(
        [
            "--config",
            '{"solid_flow_mult": 0.85, "propagate_layers": 1}',
            "--out",
            str(out_inline),
            "--no-open",
        ]
    )
    assert rc_inline == 0
    html_inline = out_inline.read_text(encoding="utf-8")
    assert "window.__HULLGUARD_PREVIEW_CONFIG__ =" in html_inline
    assert '"solid_flow_mult": 0.85' in html_inline


def test_preview_context_and_theme_flags(tmp_path: Path) -> None:
    preview = _load_preview_module()
    out_file = tmp_path / "preset_dark.html"
    rc = preview.main(
        [
            "--scope",
            "preset",
            "--has-preset-override",
            "--read-only",
            "--theme",
            "dark",
            "--out",
            str(out_file),
            "--no-open",
        ]
    )
    assert rc == 0
    content = out_file.read_text(encoding="utf-8")
    assert '<html lang="en" data-orca-theme="dark">' in content
    assert (
        'window.__HULLGUARD_PREVIEW_CONTEXT__ = '
        '{"scope": "preset", "readOnly": true, "hasPresetOverride": true};'
    ) in content


def test_preview_error_exit_codes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    preview = _load_preview_module()

    assert preview.main(["--config", "[]", "--no-open"]) == 1
    assert "top-level object" in capsys.readouterr().err

    assert preview.main(["--config", "{not-json", "--no-open"]) == 1
    assert "preview_config_ui error:" in capsys.readouterr().err

    missing = tmp_path / "missing.json"
    assert preview.main(["--config", str(missing), "--no-open"]) == 1

    assert preview.main(["--unknown-flag"]) == 2
