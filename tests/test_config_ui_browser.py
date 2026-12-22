"""Playwright Chromium behavioral tests for HullGuard's custom HTML Config UI (Issue #15)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

from hullguard import HullGuardConfig, render_config_ui  # noqa: E402
from tests._helpers import load_script_module  # noqa: E402

pytestmark = pytest.mark.browser


@pytest.fixture(scope="session")
def browser() -> Iterator[Any]:
    with playwright_sync.sync_playwright() as p:
        chromium = p.chromium.launch(headless=True)
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.fixture()
def page(browser: Any) -> Iterator[Any]:
    context = browser.new_context()
    pg = context.new_page()
    try:
        yield pg
    finally:
        context.close()


def _disable_switch_transitions(page: Any) -> None:
    page.add_style_tag(content=".hg-switch, .hg-switch-thumb { transition: none !important; }")


_ORCA_BRIDGE_INIT_SCRIPT_TEMPLATE = """
(function () {
  var cfgCb = null;
  var themeCb = null;
  var ctx = __CONTEXT_JSON__;
  var currentCfg = __CONFIG_JSON__;
  var host = {
    savedPayloads: [],
    restoreCalls: 0,
    setTheme: function (theme) {
      if (themeCb) themeCb(theme);
    },
    setReadOnly: function (ro) {
      ctx.readOnly = ro === undefined ? true : Boolean(ro);
      if (cfgCb) cfgCb(Object.assign({}, currentCfg));
    }
  };
  window.__orcaTestHost = host;
  window.orca = {
    getContext: function () {
      return Object.assign({}, ctx);
    },
    getConfig: function () {
      return Object.assign({}, currentCfg);
    },
    saveConfig: function (payload) {
      host.savedPayloads.push(payload);
      currentCfg = Object.assign({}, payload);
      if (ctx.scope === "preset") {
        ctx.hasPresetOverride = true;
      }
      if (cfgCb) cfgCb(Object.assign({}, currentCfg));
    },
    restoreDefaults: function () {
      host.restoreCalls += 1;
      ctx.hasPresetOverride = false;
      currentCfg = {};
      if (cfgCb) cfgCb({});
    },
    onConfig: function (cb) {
      cfgCb = cb;
      cb(Object.assign({}, currentCfg));
    },
    onTheme: function (cb) {
      themeCb = cb;
    }
  };
})();
"""


def _open_advanced(page: Any) -> None:
    trigger = page.locator("#advanced-details-trigger")
    trigger.click()
    assert trigger.get_attribute("aria-expanded") == "true"
    assert page.locator("#advanced-details").get_attribute("data-state") == "open"


def _resolve_color_rgb(page: Any, css_color: str) -> tuple[int, int, int]:
    """Resolve any CSS color (including `oklch(...)`) to `(r, g, b)` via 2D canvas."""
    rgb: list[int] = page.evaluate(
        """c => {
          const canvas = document.createElement('canvas');
          canvas.width = 1;
          canvas.height = 1;
          const ctx = canvas.getContext('2d');
          ctx.fillStyle = c;
          ctx.fillRect(0, 0, 1, 1);
          const d = ctx.getImageData(0, 0, 1, 1).data;
          return [d[0], d[1], d[2]];
        }""",
        css_color,
    )
    return (rgb[0], rgb[1], rgb[2])


def _assert_rgb_close(actual: tuple[int, int, int], expected: tuple[int, int, int]) -> None:
    for a, e in zip(actual, expected, strict=True):
        assert abs(a - e) <= 2, f"Color {actual} not within ±2 of {expected}"


def _mount_config_ui_with_orca_bridge(
    page: Any,
    tmp_path: Path,
    filename: str,
    *,
    initial_config: dict[str, Any] | None = None,
    scope: str = "global",
    read_only: bool = False,
    has_preset_override: bool = False,
) -> Path:
    context_json = json.dumps(
        {
            "scope": scope,
            "readOnly": read_only,
            "hasPresetOverride": has_preset_override,
        }
    )
    config_json = json.dumps({} if initial_config is None else initial_config)
    page.add_init_script(
        _ORCA_BRIDGE_INIT_SCRIPT_TEMPLATE.replace("__CONTEXT_JSON__", context_json).replace(
            "__CONFIG_JSON__", config_json
        )
    )
    ui_file = tmp_path / filename
    ui_file.write_text(render_config_ui(), encoding="utf-8")
    page.goto(ui_file.as_uri())
    return ui_file


def test_all_five_switches_toggle_aria_checked_and_computed_styles(page: Any) -> None:
    page.set_content(render_config_ui())
    _disable_switch_transitions(page)

    # Expand Advanced Settings so all 5 switches are visible and clickable
    _open_advanced(page)

    switch_ids = [
        "field-enabled",
        "field-attenuate_transition_bridges",
        "field-preserve_top_backing_layer",
        "field-enable_graduated_flow_decay",
        "field-emit_debug_comments",
    ]
    for switch_id in switch_ids:
        btn = page.locator(f"#{switch_id}")
        thumb = btn.locator(".hg-switch-thumb")

        before = {
            "checked": btn.get_attribute("aria-checked"),
            "bg": btn.evaluate("el => getComputedStyle(el).backgroundColor"),
            "tx": thumb.evaluate("el => getComputedStyle(el).transform"),
        }

        btn.click()
        after_first = {
            "checked": btn.get_attribute("aria-checked"),
            "bg": btn.evaluate("el => getComputedStyle(el).backgroundColor"),
            "tx": thumb.evaluate("el => getComputedStyle(el).transform"),
        }

        assert after_first["checked"] != before["checked"]
        assert after_first["bg"] != before["bg"]
        assert after_first["tx"] != before["tx"]

        if switch_id == "field-enabled":
            assert "enabled = false" in page.locator("#banners-region").inner_text()
        else:
            badge = page.locator("#badge-customized-count")
            assert badge.is_visible()
            assert badge.inner_text() == "1 customized"

        btn.click()
        after_second = {
            "checked": btn.get_attribute("aria-checked"),
            "bg": btn.evaluate("el => getComputedStyle(el).backgroundColor"),
            "tx": thumb.evaluate("el => getComputedStyle(el).transform"),
        }
        assert after_second == before


def test_solid_flow_mult_bidirectional_slider_and_text_sync(page: Any) -> None:
    page.set_content(render_config_ui())

    num_input = page.locator("#field-solid_flow_mult")
    slider = page.locator("#slider-solid_flow_mult")
    flow_badge = page.locator(".hg-flow-badge")
    err_el = page.locator("#err-solid_flow_mult")
    save_btn = page.locator("#btn-save")

    assert num_input.input_value() == "0.90"
    assert float(slider.get_attribute("aria-valuenow")) == pytest.approx(0.9)
    assert flow_badge.inner_text() == "-10% flow"

    # Text -> slider sync (2-decimal value)
    num_input.fill("0.80")
    assert float(slider.get_attribute("aria-valuenow")) == pytest.approx(0.8)
    assert flow_badge.inner_text() == "-20% flow"
    assert save_btn.is_enabled()

    # Preserve 3-decimal value unsnapped in text box while syncing slider
    num_input.fill("0.875")
    assert num_input.input_value() == "0.875"
    assert float(slider.get_attribute("aria-valuenow")) == pytest.approx(0.875, abs=0.01)
    assert save_btn.is_enabled()

    # Out-of-range input preserves previous valid slider value, shows error, disables Save
    prev_slider = float(slider.get_attribute("aria-valuenow"))
    num_input.fill("0.50")
    assert float(slider.get_attribute("aria-valuenow")) == pytest.approx(prev_slider)
    assert err_el.is_visible()
    assert err_el.inner_text() == "Must be between 0.75 and 1.00."
    assert save_btn.is_disabled()

    # Empty string renders "invalid" badge instead of "0% flow"
    num_input.fill("")
    assert flow_badge.inner_text() == "invalid"
    assert err_el.is_visible()
    assert save_btn.is_disabled()

    # Slider -> text sync via keyboard (End -> 1.00, 5x ArrowLeft -> 0.95)
    slider.focus()
    slider.press("End")
    for _ in range(5):
        slider.press("ArrowLeft")
    assert num_input.input_value() == "0.95"
    assert flow_badge.inner_text() == "-5% flow"
    assert save_btn.is_enabled()

    # Neutral 1.00 triggers top inactive notice
    num_input.fill("1.00")
    assert "Flow multiplier is 1.00" in page.locator("#banners-region").inner_text()


def test_cuj2_live_validation_int_nonempty_and_disjoint_overlap(page: Any) -> None:
    page.set_content(render_config_ui())

    prop_input = page.locator("#field-propagate_layers")
    prop_err = page.locator("#err-propagate_layers")
    save_btn = page.locator("#btn-save")

    for bad_int in ("1.5", "", "-1", "11"):
        prop_input.fill(bad_int)
        assert prop_err.is_visible()
        assert prop_input.get_attribute("aria-invalid") == "true"
        assert save_btn.is_disabled()

    prop_input.fill("1")
    assert prop_err.is_hidden()
    assert save_btn.is_enabled()

    # Open Advanced -> Expert/Caution validation
    _open_advanced(page)
    target_area = page.locator("#field-target_solid_types")
    excl_area = page.locator("#field-excluded_surface_types")
    adv_err_badge = page.locator("#badge-advanced-errors")

    # Non-empty requirement on target_solid_types
    target_area.fill("   \n  ")
    assert page.locator("#err-target_solid_types").is_visible()
    assert adv_err_badge.inner_text() == "1 error"
    assert save_btn.is_disabled()

    # Case-insensitive overlap flags BOTH textareas simultaneously
    target_area.fill("Internal solid infill\ntop surface")
    assert target_area.get_attribute("aria-invalid") == "true"
    assert excl_area.get_attribute("aria-invalid") == "true"
    assert "top surface" in page.locator("#err-target_solid_types").inner_text().lower()
    assert "top surface" in page.locator("#err-excluded_surface_types").inner_text().lower()
    assert adv_err_badge.inner_text() == "2 errors"
    assert save_btn.is_disabled()

    # Fixing overlap re-enables Save and clears badge
    target_area.fill("Internal solid infill")
    assert target_area.get_attribute("aria-invalid") is None
    assert excl_area.get_attribute("aria-invalid") is None
    assert adv_err_badge.is_hidden()
    assert save_btn.is_enabled()


def test_cuj3_and_cuj5_legacy_migration_wrong_type_auto_expand_and_save(
    page: Any,
    tmp_path: Path,
) -> None:
    _mount_config_ui_with_orca_bridge(
        page,
        tmp_path,
        "ui_cuj3_5.html",
        initial_config={
            "enable_speed_smoothing": False,
            "enable_flow_attenuation": False,
            "solid_flow_mult": 0.85,
            "target_solid_types": "Internal solid infill",
        },
    )

    assert page.locator("#badge-scope").inner_text() == "Plugins Dialog"
    banners_text = page.locator("#banners-region").inner_text()
    assert "enable_flow_attenuation" in banners_text
    assert "enable_speed_smoothing" in banners_text
    assert "Folded enable_flow_attenuation: false -> enabled: false." in banners_text
    assert "enabled = false" in banners_text

    # Folded enabled=false and auto-expanded Advanced on loaded wrong-type field
    assert page.locator("#field-enabled").get_attribute("aria-checked") == "false"
    assert page.locator("#advanced-details").get_attribute("data-state") == "open"
    assert page.locator("#advanced-details-trigger").get_attribute("aria-expanded") == "true"
    assert page.locator("#badge-advanced-errors").inner_text() == "1 error"
    assert page.locator("#err-target_solid_types").is_visible()
    assert page.locator("#btn-save").is_disabled()

    # Fix loaded wrong type and click Save -> clean 13-key payload persisted
    target_area = page.locator("#field-target_solid_types")
    target_area.fill("")
    target_area.fill("Internal solid infill")
    assert page.locator("#btn-save").is_enabled()
    page.locator("#btn-save").click()

    assert page.locator("#status-caption").inner_text() == "Saved"
    saved_list = page.evaluate("() => window.__orcaTestHost.savedPayloads")
    assert len(saved_list) == 1
    saved = saved_list[0]
    assert set(saved) == set(HullGuardConfig().to_dict())
    assert saved["enabled"] is False
    assert saved["solid_flow_mult"] == 0.85
    assert saved["target_solid_types"] == ["Internal solid infill"]


def test_cuj4_restore_undo_preset_override_readonly_and_live_theme(
    page: Any, tmp_path: Path
) -> None:
    # 1. Global dialog: Restore Defaults + Undo + Undo dismissal on subsequent edit
    page.set_content(render_config_ui())
    mult = page.locator("#field-solid_flow_mult")
    mult.fill("0.85")
    page.locator("#btn-restore").click()
    assert mult.input_value() == "0.90"
    assert "Defaults loaded" in page.locator("#banners-region").inner_text()

    undo_btn = page.locator("#btn-undo-restore")
    assert undo_btn.is_visible()
    undo_btn.click()
    assert mult.input_value() == "0.85"
    assert undo_btn.is_hidden()

    # Restoring again then editing any field dismisses Undo automatically
    page.locator("#btn-restore").click()
    assert page.locator("#btn-undo-restore").is_visible()
    mult.fill("0.88")
    assert page.locator("#btn-undo-restore").is_hidden()

    # 2. Preset scope + Read-Only preset + live onTheme("dark" | "light")
    ctx2 = page.context.browser.new_context()
    try:
        p2 = ctx2.new_page()
        _mount_config_ui_with_orca_bridge(
            p2,
            tmp_path,
            "ui_preset.html",
            initial_config={"solid_flow_mult": 0.85},
            scope="preset",
            has_preset_override=True,
        )

        assert p2.locator("#badge-scope").inner_text() == "Preset Override"
        restore_btn = p2.locator("#btn-restore")
        assert restore_btn.inner_text() == "Reset Preset Override"
        assert restore_btn.is_enabled()

        restore_btn.click()
        assert p2.evaluate("() => window.__orcaTestHost.restoreCalls") == 1
        assert p2.locator("#field-solid_flow_mult").input_value() == "0.90"
        assert restore_btn.is_disabled()

        # Live theme toggling
        p2.evaluate('() => window.__orcaTestHost.setTheme("dark")')
        assert p2.locator("html").get_attribute("data-orca-theme") == "dark"
        p2.evaluate('() => window.__orcaTestHost.setTheme("light")')
        assert p2.locator("html").get_attribute("data-orca-theme") == "light"

        # Read-only system preset disables all controls
        p2.evaluate("() => window.__orcaTestHost.setReadOnly()")
        assert p2.locator("#badge-scope").inner_text() == "Read-Only Preset"
        assert p2.locator("#btn-save").is_disabled()
        assert p2.locator("#btn-restore").is_disabled()
        assert p2.locator("#field-solid_flow_mult").is_disabled()
        assert p2.locator("#slider-solid_flow_mult").get_attribute("data-disabled") is not None
        assert p2.locator("#field-enabled").is_disabled()
        _open_advanced(p2)
        assert p2.locator("#field-m82_resync_mode").is_disabled()
        assert p2.locator("#field-target_solid_types").is_disabled()
    finally:
        ctx2.close()


def test_preview_config_ui_script_output_in_chromium(page: Any, tmp_path: Path) -> None:
    preview = load_script_module("hullguard_preview_script", "scripts/preview_config_ui.py")

    out_html = tmp_path / "preview_cuj.html"
    rc = preview.main(
        [
            "--config",
            '{"enable_speed_smoothing": false, "enable_flow_attenuation": false, '
            '"solid_flow_mult": 0.50}',
            "--scope",
            "preset",
            "--has-preset-override",
            "--theme",
            "dark",
            "--out",
            str(out_html),
            "--no-open",
        ]
    )
    assert rc == 0

    page.goto(out_html.resolve().as_uri())
    assert page.locator("html").get_attribute("data-orca-theme") == "dark"
    assert page.locator("#badge-scope").inner_text() == "Preset Override"
    banners = page.locator("#banners-region").inner_text()
    assert "enable_flow_attenuation: false -> enabled: false" in banners
    assert page.locator("#err-solid_flow_mult").inner_text() == "Must be between 0.75 and 1.00."
    assert page.locator("#btn-save").is_disabled()


def test_m82_resync_select_custom_styling_and_interaction(page: Any, tmp_path: Path) -> None:
    outbound_requests: list[str] = []
    page.on(
        "request",
        lambda req: (
            outbound_requests.append(req.url)
            if req.url.startswith(("http://", "https://"))
            else None
        ),
    )

    _mount_config_ui_with_orca_bridge(page, tmp_path, "ui_select.html")
    page.add_style_tag(content=".hg-select, .hg-select-chevron { transition: none !important; }")

    _open_advanced(page)

    sel = page.locator("#field-m82_resync_mode")
    chevron = sel.locator(".hg-select-chevron")

    sel.wait_for(state="visible")
    assert sel.is_visible()
    assert sel.get_attribute("role") == "combobox"
    assert chevron.is_visible()
    assert chevron.evaluate("el => getComputedStyle(el).pointerEvents") == "none"

    viewport = page.viewport_size
    assert viewport is not None

    # Light theme flat shadcn styling and visible #root-portaled listbox
    page.evaluate('() => window.__orcaTestHost.setTheme("light")')
    light_styles = sel.evaluate(
        """el => {
          const cs = getComputedStyle(el);
          return {
            backgroundColor: cs.backgroundColor,
            backgroundImage: cs.backgroundImage,
            borderTopStyle: cs.borderTopStyle,
            borderTopWidth: cs.borderTopWidth,
            borderRadius: cs.borderRadius
          };
        }"""
    )
    _assert_rgb_close(_resolve_color_rgb(page, light_styles["backgroundColor"]), (255, 255, 255))
    assert light_styles["backgroundImage"] == "none"
    assert light_styles["borderTopStyle"] == "solid"
    assert light_styles["borderTopWidth"] == "1px"
    input_radius = page.locator("#field-propagate_layers").evaluate(
        "el => getComputedStyle(el).borderRadius"
    )
    assert light_styles["borderRadius"] == input_radius
    assert float(light_styles["borderRadius"].removesuffix("px")) > 0

    sel.click()
    light_listbox = page.locator('#root [role="listbox"]')
    light_listbox.wait_for(state="visible")
    light_box = light_listbox.bounding_box()
    assert light_box is not None
    assert light_box["y"] >= 0 and light_box["y"] + light_box["height"] <= viewport["height"]
    page.keyboard.press("Escape")
    light_listbox.wait_for(state="hidden")

    # Dark theme flat shadcn styling and visible #root-portaled listbox
    page.evaluate('() => window.__orcaTestHost.setTheme("dark")')
    dark_styles = sel.evaluate(
        """el => {
          const cs = getComputedStyle(el);
          return {
            backgroundColor: cs.backgroundColor,
            color: cs.color
          };
        }"""
    )
    _assert_rgb_close(_resolve_color_rgb(page, dark_styles["backgroundColor"]), (28, 25, 23))
    _assert_rgb_close(_resolve_color_rgb(page, dark_styles["color"]), (250, 250, 249))

    sel.click()
    dark_listbox = page.locator('#root [role="listbox"]')
    dark_listbox.wait_for(state="visible")
    dark_box = dark_listbox.bounding_box()
    assert dark_box is not None
    assert dark_box["y"] >= 0 and dark_box["y"] + dark_box["height"] <= viewport["height"]

    # Interactive selection, customized count, and save payload
    page.get_by_role("option", name="Propagate E offset").click()
    badge = page.locator("#badge-customized-count")
    assert badge.is_visible()
    assert badge.inner_text() == "1 customized"

    page.locator("#btn-save").click()
    saved_list = page.evaluate("() => window.__orcaTestHost.savedPayloads")
    assert len(saved_list) == 1
    assert saved_list[0]["m82_resync_mode"] == "offset_propagate"

    # Read-only disabling syncs select disabled state and dims custom chevron
    page.evaluate("() => window.__orcaTestHost.setReadOnly(true)")
    assert sel.is_disabled()
    assert float(chevron.evaluate("el => getComputedStyle(el).opacity")) <= 0.5

    # Zero outbound HTTP/HTTPS requests across load and interactions
    assert outbound_requests == []


def test_header_brand_icon_renders_in_light_and_dark_themes(page: Any, tmp_path: Path) -> None:
    _mount_config_ui_with_orca_bridge(page, tmp_path, "ui_icon.html")

    icon = page.locator(".hg-header-brand .hg-brand-icon")
    assert icon.is_visible()
    box = icon.bounding_box()
    assert box is not None
    assert box["width"] >= 30 and box["height"] >= 30

    paths = icon.locator("path")
    assert paths.count() == 6

    # Verify Light theme fills
    page.evaluate('() => window.__orcaTestHost.setTheme("light")')
    assert paths.nth(0).evaluate("el => getComputedStyle(el).fill") == "rgb(0, 136, 122)"
    assert paths.nth(2).evaluate("el => getComputedStyle(el).fill") == "rgb(17, 90, 86)"

    # Verify Dark theme fills
    page.evaluate('() => window.__orcaTestHost.setTheme("dark")')
    assert paths.nth(0).evaluate("el => getComputedStyle(el).fill") == "rgb(0, 187, 167)"
    assert paths.nth(2).evaluate("el => getComputedStyle(el).fill") == "rgb(13, 122, 114)"


def _format_expected_default(key: str, value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if key == "solid_flow_mult":
            return f"{value:.2f}"
        return f"{value:.1f}" if value.is_integer() else str(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    return str(value)


def test_default_value_badges_render_uniformly_in_light_and_dark_themes(
    page: Any,
    browser: Any,
    tmp_path: Path,
) -> None:
    ui_file = _mount_config_ui_with_orca_bridge(page, tmp_path, "ui_default_badges.html")

    _open_advanced(page)
    page.locator('.hg-default-badge[data-default-for="min_solid_e_mm"]').wait_for(state="visible")

    defaults = HullGuardConfig().to_dict()
    badges = page.locator(".hg-default-badge")
    assert badges.count() == len(defaults) == 13

    for key, val in defaults.items():
        badge = page.locator(f'.hg-default-badge[data-default-for="{key}"]')
        assert badge.count() == 1
        assert badge.is_visible()
        assert badge.text_content() == f"default: {_format_expected_default(key, val)}"
        sibling_info = badge.evaluate(
            """el => {
                const prev = el.previousElementSibling;
                const row = el.closest('.hg-label-row');
                return {
                    hasLabelRow: Boolean(row),
                    prevTag: prev ? prev.tagName : null,
                    prevClass: prev ? prev.className : null,
                    prevText: prev ? prev.textContent : null
                };
            }"""
        )
        assert sibling_info["hasLabelRow"] is True
        assert sibling_info["prevTag"] == "CODE"
        assert "hg-code" in (sibling_info["prevClass"] or "")
        assert sibling_info["prevText"] == key

    style_script = (
        "els => els.map(el => { const s = getComputedStyle(el); "
        "return [s.backgroundColor, s.borderTopColor, s.color]; })"
    )

    page.evaluate('() => window.__orcaTestHost.setTheme("light")')
    light_styles = [tuple(item) for item in badges.evaluate_all(style_script)]
    assert set(light_styles) == {("rgb(240, 253, 244)", "rgb(187, 247, 208)", "rgb(22, 101, 52)")}

    page.evaluate('() => window.__orcaTestHost.setTheme("dark")')
    dark_styles = [tuple(item) for item in badges.evaluate_all(style_script)]
    assert set(dark_styles) == {("rgb(22, 101, 52)", "rgb(21, 128, 61)", "rgb(240, 253, 244)")}

    # Verify standalone @media (prefers-color-scheme: dark) fallback without window.orca
    dark_ctx = browser.new_context(color_scheme="dark")
    try:
        dark_pg = dark_ctx.new_page()
        dark_pg.goto(ui_file.as_uri())
        _open_advanced(dark_pg)
        dark_pg.locator('.hg-default-badge[data-default-for="min_solid_e_mm"]').wait_for(
            state="visible"
        )
        fallback_badges = dark_pg.locator(".hg-default-badge")
        assert fallback_badges.count() == 13
        fallback_styles = [tuple(item) for item in fallback_badges.evaluate_all(style_script)]
        assert set(fallback_styles) == {
            ("rgb(22, 101, 52)", "rgb(21, 128, 61)", "rgb(240, 253, 244)")
        }
    finally:
        dark_ctx.close()
