"""Unit and offline hygiene tests for HullGuard custom HTML configuration UI (Issue #6)."""

from __future__ import annotations

import dataclasses
import html.parser
import json
import re
from pathlib import Path

import pytest

import hullguard
from hullguard import HullGuardConfig, render_config_ui
from hullguard.config import DEPRECATED_CONFIG_KEYS
from hullguard.config_ui import UI_FIELD_META, _escape_json_for_script, build_ui_schema


class _SchemaScriptParser(html.parser.HTMLParser):
    """Minimal HTML parser extracting `<script id="hullguard-schema">` text."""

    def __init__(self) -> None:
        super().__init__()
        self._in_schema = False
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            attr_map = dict(attrs)
            if attr_map.get("id") == "hullguard-schema":
                self._in_schema = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_schema:
            self._in_schema = False

    def handle_data(self, data: str) -> None:
        if self._in_schema:
            self.chunks.append(data)


def test_ui_field_meta_has_exact_parity_with_hullguard_config() -> None:
    config_fields = [f.name for f in dataclasses.fields(HullGuardConfig)]
    assert len(config_fields) == 13
    assert set(UI_FIELD_META) == set(config_fields)
    assert list(UI_FIELD_META) == [
        "enabled",
        "solid_flow_mult",
        "propagate_layers",
        "attenuate_transition_bridges",
        "preserve_top_backing_layer",
        "enable_graduated_flow_decay",
        "m82_resync_mode",
        "min_solid_e_mm",
        "solid_jump_ratio",
        "min_prev_sparse_e_mm",
        "emit_debug_comments",
        "target_solid_types",
        "excluded_surface_types",
    ]


def test_build_ui_schema_round_trip_and_structure() -> None:
    schema = build_ui_schema()
    round_tripped = json.loads(json.dumps(schema))
    assert round_tripped == schema

    assert schema["schema_version"] == 1
    assert isinstance(schema["schema_version"], int)
    assert len(schema["fields"]) == 13
    assert schema["deprecated_keys"] == sorted(DEPRECATED_CONFIG_KEYS)
    assert schema["cross_field_rules"] == [
        {
            "rule": "disjoint_casefold",
            "fields": ["target_solid_types", "excluded_surface_types"],
        }
    ]

    by_name = {f["name"]: f for f in schema["fields"]}
    assert by_name["enabled"]["tier"] == "primary"
    assert by_name["solid_flow_mult"]["tier"] == "primary"
    assert by_name["propagate_layers"]["tier"] == "primary"
    assert by_name["m82_resync_mode"]["choices"] == [
        {"value": "local_g92", "label": "Local G92 resync (default)"},
        {"value": "offset_propagate", "label": "Propagate E offset"},
    ]
    assert by_name["target_solid_types"]["allow_empty"] is False
    assert by_name["excluded_surface_types"]["allow_empty"] is True
    assert by_name["target_solid_types"]["caution"]


def test_build_ui_schema_fails_if_field_meta_drifts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(UI_FIELD_META, "emit_debug_comments")
    with pytest.raises(RuntimeError, match="out of sync"):
        build_ui_schema()


def test_render_config_ui_embeds_valid_schema_and_is_exported() -> None:
    assert "render_config_ui" in hullguard.__all__
    rendered = render_config_ui()
    assert rendered == hullguard.render_config_ui()

    parser = _SchemaScriptParser()
    parser.feed(rendered)
    parser.close()
    raw_json = "".join(parser.chunks).strip()
    assert raw_json
    parsed = json.loads(raw_json)
    assert parsed == build_ui_schema()


def test_render_config_ui_escapes_script_sensitive_characters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    escaped = _escape_json_for_script('{"note": "</script>&<tag>"}')
    assert "</script>" not in escaped
    assert "&" not in escaped
    assert "<" not in escaped
    assert ">" not in escaped
    assert escaped == '{"note": "\\u003c/script\\u003e\\u0026\\u003ctag\\u003e"}'

    monkeypatch.setitem(
        UI_FIELD_META["enabled"],
        "description",
        "Unsafe </script> & <tag> test",
    )
    rendered = render_config_ui()
    assert "Unsafe \\u003c/script\\u003e \\u0026 \\u003ctag\\u003e test" in rendered


def test_render_config_ui_missing_placeholder_raises_runtime_error(
    tmp_path: Path,
) -> None:
    bad_template = tmp_path / "missing_placeholder.html"
    bad_template.write_text("<html><body>no placeholder</body></html>", encoding="utf-8")
    with pytest.raises(RuntimeError, match="missing placeholder"):
        render_config_ui(template_path=bad_template)


_URL_ATTRS = frozenset({"src", "href", "action", "srcset", "formaction", "poster", "data"})
_EXTERNAL_URL_RE = re.compile(r"(?i)(?:https?:)?//")
_CSS_URL_RE = re.compile(r"(?i)url\(\s*['\"]?\s*(?:https?:)?//")
_CSS_IMPORT_RE = re.compile(r"(?i)@import\s+(?:url\(\s*)?['\"]?\s*(?:https?:)?//")
_MAX_HTML_BYTES = 524_288


class _OfflineHygieneParser(html.parser.HTMLParser):
    """Inspect HTML element attributes and `<style>` blocks while skipping `<script>` bodies."""

    def __init__(self) -> None:
        super().__init__()
        self._in_style = False
        self.violations: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower_tag = tag.lower()
        if lower_tag == "style":
            self._in_style = True
        for name, value in attrs:
            if not value:
                continue
            lower_name = name.lower()
            if lower_tag == "link" and lower_name == "href" and _EXTERNAL_URL_RE.search(value):
                self.violations.append(f"<link href={value!r}>")
            elif lower_name in _URL_ATTRS and _EXTERNAL_URL_RE.search(value):
                self.violations.append(f"<{lower_tag} {lower_name}={value!r}>")
            elif lower_name == "style" and (
                _CSS_URL_RE.search(value) or _CSS_IMPORT_RE.search(value)
            ):
                self.violations.append(f"inline style={value!r}")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_style and (_CSS_URL_RE.search(data) or _CSS_IMPORT_RE.search(data)):
            self.violations.append("<style> block contains external url()/@import")


def test_render_config_ui_is_offline_safe_and_host_themed() -> None:
    rendered = render_config_ui()

    # Uncompressed single-file HTML budget (512 KB, approved in Slice 3 / #71)
    assert len(rendered.encode("utf-8")) < _MAX_HTML_BYTES

    # Structural HTML/CSS URL scanning (skips <script> ReactDOM XML namespaces & error strings)
    parser = _OfflineHygieneParser()
    parser.feed(rendered)
    parser.close()
    assert parser.violations == []

    # Disallowed browser APIs in OrcaSlicer WebView sandbox
    assert "localStorage" not in rendered
    assert "window.confirm" not in rendered

    # Required OrcaSlicer host CSS bridge variables & live theme hook
    for css_var in (
        "--orca-bg",
        "--orca-fg",
        "--orca-muted",
        "--orca-border",
        "--orca-accent",
        "--orca-accent-fg",
        "--orca-font",
        "data-orca-theme",
    ):
        assert css_var in rendered


def test_config_ui_imports_without_orca_dependency() -> None:
    import sys

    assert "orca" not in sys.modules
    assert "hullguard.config_ui" in sys.modules


def test_read_bundled_template_missing_asset_has_actionable_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from hullguard import config_ui

    class _MissingResource:
        def joinpath(self, _path: str) -> _MissingResource:
            return self

        def read_text(self, *, encoding: str = "utf-8") -> str:
            del encoding
            raise FileNotFoundError("assets/config_ui.html")

    config_ui._read_bundled_template.cache_clear()
    try:
        monkeypatch.setattr(config_ui.resources, "files", lambda _pkg: _MissingResource())
        with pytest.raises(FileNotFoundError, match=r"python scripts/dev\.py ui-build"):
            config_ui._read_bundled_template()
    finally:
        config_ui._read_bundled_template.cache_clear()
