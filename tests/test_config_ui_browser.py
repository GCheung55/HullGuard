"""Playwright Chromium behavioral tests for HullGuard's custom HTML Config UI (Issue #15)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

from hullguard import HullGuardConfig, render_config_ui  # noqa: E402

pytestmark = pytest.mark.browser

REPO_ROOT = Path(__file__).resolve().parent.parent
PREVIEW_SCRIPT = REPO_ROOT / "scripts" / "preview_config_ui.py"


@pytest.fixture(scope="session")
def browser():  # type: ignore[no-untyped-def]
    with playwright_sync.sync_playwright() as p:
        chromium = p.chromium.launch(headless=True)
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.fixture()
def page(browser):  # type: ignore[no-untyped-def]
    context = browser.new_context()
    pg = context.new_page()
    try:
        yield pg
    finally:
        context.close()


def _disable_switch_transitions(page) -> None:  # type: ignore[no-untyped-def]
    page.add_style_tag(content=".hg-switch, .hg-switch-thumb { transition: none !important; }")


def test_all_five_switches_toggle_aria_checked_and_computed_styles(page) -> None:  # type: ignore[no-untyped-def]
    page.set_content(render_config_ui())
    _disable_switch_transitions(page)

    # Expand Advanced Settings so all 5 switches are visible and clickable
    page.locator("#advanced-details > summary").click()
    assert page.locator("#advanced-details").evaluate("el => el.open") is True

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


def test_solid_flow_mult_bidirectional_slider_and_text_sync(page) -> None:  # type: ignore[no-untyped-def]
    page.set_content(render_config_ui())

    num_input = page.locator("#field-solid_flow_mult")
    slider = page.locator("#slider-solid_flow_mult")
    flow_badge = page.locator(".hg-flow-badge")
    err_el = page.locator("#err-solid_flow_mult")
    save_btn = page.locator("#btn-save")

    assert num_input.input_value() == "0.90"
    assert slider.input_value() == "0.9"
    assert flow_badge.inner_text() == "-10% flow"

    # Text -> slider sync (2-decimal value)
    num_input.fill("0.80")
    assert slider.input_value() == "0.8"
    assert flow_badge.inner_text() == "-20% flow"
    assert save_btn.is_enabled()

    # Preserve 3-decimal value unsnapped in text box while syncing slider
    num_input.fill("0.875")
    assert num_input.input_value() == "0.875"
    assert slider.input_value() in ("0.87", "0.88")
    assert save_btn.is_enabled()

    # Out-of-range input preserves previous valid slider value, shows error, disables Save
    prev_slider = slider.input_value()
    num_input.fill("0.50")
    assert slider.input_value() == prev_slider
    assert err_el.is_visible()
    assert err_el.inner_text() == "Must be between 0.75 and 1.00."
    assert save_btn.is_disabled()

    # Empty string renders "invalid" badge instead of "0% flow"
    num_input.fill("")
    assert flow_badge.inner_text() == "invalid"
    assert err_el.is_visible()
    assert save_btn.is_disabled()

    # Slider -> text sync
    slider.fill("0.95")
    assert num_input.input_value() == "0.95"
    assert flow_badge.inner_text() == "-5% flow"
    assert save_btn.is_enabled()

    # Neutral 1.00 triggers top inactive notice
    num_input.fill("1.00")
    assert "Flow multiplier is 1.00" in page.locator("#banners-region").inner_text()


def test_cuj2_live_validation_int_nonempty_and_disjoint_overlap(page) -> None:  # type: ignore[no-untyped-def]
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
    page.locator("#advanced-details > summary").click()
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
    page,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    page.add_init_script(
        """
        window.__savedPayloads = [];
        (function () {
          var cfgCb = null;
          var currentCfg = {
            enable_speed_smoothing: false,
            enable_flow_attenuation: false,
            solid_flow_mult: 0.85,
            target_solid_types: "Internal solid infill"
          };
          window.orca = {
            getContext: function () {
              return { scope: "global", readOnly: false, hasPresetOverride: false };
            },
            getConfig: function () { return Object.assign({}, currentCfg); },
            saveConfig: function (payload) {
              window.__savedPayloads.push(payload);
              currentCfg = Object.assign({}, payload);
              if (cfgCb) cfgCb(Object.assign({}, currentCfg));
            },
            restoreDefaults: function () {
              currentCfg = {};
              if (cfgCb) cfgCb({});
            },
            onConfig: function (cb) {
              cfgCb = cb;
              cb(Object.assign({}, currentCfg));
            },
            onTheme: function (_cb) {}
          };
        })();
        """
    )
    ui_file = tmp_path / "ui_cuj3_5.html"
    ui_file.write_text(render_config_ui(), encoding="utf-8")
    page.goto(ui_file.as_uri())

    assert page.locator("#badge-scope").inner_text() == "Plugins Dialog"
    banners_text = page.locator("#banners-region").inner_text()
    assert "enable_flow_attenuation" in banners_text
    assert "enable_speed_smoothing" in banners_text
    assert "Folded enable_flow_attenuation: false -> enabled: false." in banners_text
    assert "enabled = false" in banners_text

    # Folded enabled=false and auto-expanded Advanced on loaded wrong-type field
    assert page.locator("#field-enabled").get_attribute("aria-checked") == "false"
    assert page.locator("#advanced-details").evaluate("el => el.open") is True
    assert page.locator("#badge-advanced-errors").inner_text() == "1 error"
    assert page.locator("#err-target_solid_types").is_visible()
    assert page.locator("#btn-save").is_disabled()

    # Fix loaded wrong type and click Save -> clean 13-key payload persisted
    page.locator("#field-target_solid_types").fill("Internal solid infill")
    assert page.locator("#btn-save").is_enabled()
    page.locator("#btn-save").click()

    assert page.locator("#status-caption").inner_text() == "Saved"
    saved_list = page.evaluate("() => window.__savedPayloads")
    assert len(saved_list) == 1
    saved = saved_list[0]
    assert set(saved) == set(HullGuardConfig().to_dict())
    assert saved["enabled"] is False
    assert saved["solid_flow_mult"] == 0.85
    assert saved["target_solid_types"] == ["Internal solid infill"]


def test_cuj4_restore_undo_preset_override_readonly_and_live_theme(page, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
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
        p2.add_init_script(
            """
            window.__restoreCalls = 0;
            (function () {
              var cfgCb = null;
              var themeCb = null;
              var ctx = { scope: "preset", readOnly: false, hasPresetOverride: true };
              var currentCfg = { solid_flow_mult: 0.85 };
              window.orca = {
                getContext: function () { return Object.assign({}, ctx); },
                getConfig: function () { return Object.assign({}, currentCfg); },
                saveConfig: function (obj) {
                  currentCfg = Object.assign({}, obj);
                  ctx.hasPresetOverride = true;
                  if (cfgCb) cfgCb(Object.assign({}, currentCfg));
                },
                restoreDefaults: function () {
                  window.__restoreCalls += 1;
                  ctx.hasPresetOverride = false;
                  currentCfg = {};
                  if (cfgCb) cfgCb({});
                },
                onConfig: function (cb) {
                  cfgCb = cb;
                  cb(Object.assign({}, currentCfg));
                },
                onTheme: function (cb) { themeCb = cb; }
              };
              window.__hostTrigger = {
                setTheme: function (t) { if (themeCb) themeCb(t); },
                setReadOnly: function () { ctx.readOnly = true; cfgCb(currentCfg); }
              };
            })();
            """
        )
        preset_file = tmp_path / "ui_preset.html"
        preset_file.write_text(render_config_ui(), encoding="utf-8")
        p2.goto(preset_file.as_uri())

        assert p2.locator("#badge-scope").inner_text() == "Preset Override"
        restore_btn = p2.locator("#btn-restore")
        assert restore_btn.inner_text() == "Reset Preset Override"
        assert restore_btn.is_enabled()

        restore_btn.click()
        assert p2.evaluate("() => window.__restoreCalls") == 1
        assert p2.locator("#field-solid_flow_mult").input_value() == "0.90"
        assert restore_btn.is_disabled()

        # Live theme toggling
        p2.evaluate('() => window.__hostTrigger.setTheme("dark")')
        assert p2.locator("html").get_attribute("data-orca-theme") == "dark"
        p2.evaluate('() => window.__hostTrigger.setTheme("light")')
        assert p2.locator("html").get_attribute("data-orca-theme") == "light"

        # Read-only system preset disables all controls
        p2.evaluate("() => window.__hostTrigger.setReadOnly()")
        assert p2.locator("#badge-scope").inner_text() == "Read-Only Preset"
        assert p2.locator("#btn-save").is_disabled()
        assert p2.locator("#btn-restore").is_disabled()
        assert p2.locator("#field-solid_flow_mult").is_disabled()
        assert p2.locator("#slider-solid_flow_mult").is_disabled()
        assert p2.locator("#field-enabled").is_disabled()
        assert p2.locator("#field-m82_resync_mode").is_disabled()
        assert p2.locator("#field-target_solid_types").is_disabled()
    finally:
        ctx2.close()


def test_preview_config_ui_script_output_in_chromium(page, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("hullguard_preview_script", PREVIEW_SCRIPT)
    assert spec is not None and spec.loader is not None
    preview = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(preview)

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


def test_m82_resync_select_custom_styling_and_interaction(page, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    page.add_init_script(
        """
        window.__savedSelectPayloads = [];
        (function () {
          var cfgCb = null;
          var themeCb = null;
          var ctx = { scope: "global", readOnly: false, hasPresetOverride: false };
          var currentCfg = {};
          window.orca = {
            getContext: function () { return Object.assign({}, ctx); },
            getConfig: function () { return Object.assign({}, currentCfg); },
            saveConfig: function (payload) {
              window.__savedSelectPayloads.push(payload);
              currentCfg = Object.assign({}, payload);
              if (cfgCb) cfgCb(Object.assign({}, currentCfg));
            },
            restoreDefaults: function () {
              currentCfg = {};
              if (cfgCb) cfgCb({});
            },
            onConfig: function (cb) {
              cfgCb = cb;
              cb(Object.assign({}, currentCfg));
            },
            onTheme: function (cb) { themeCb = cb; }
          };
          window.__selectTestHost = {
            setTheme: function (t) { if (themeCb) themeCb(t); },
            setReadOnly: function (ro) {
              ctx.readOnly = ro;
              if (cfgCb) cfgCb(Object.assign({}, currentCfg));
            }
          };
        })();
        """
    )
    ui_file = tmp_path / "ui_select.html"
    ui_file.write_text(render_config_ui(), encoding="utf-8")
    page.goto(ui_file.as_uri())
    page.add_style_tag(content=".hg-select, .hg-select-chevron { transition: none !important; }")

    page.locator("#advanced-details > summary").click()
    assert page.locator("#advanced-details").evaluate("el => el.open") is True

    wrap = page.locator(".hg-select-wrap")
    sel = wrap.locator("#field-m82_resync_mode")
    chevron = wrap.locator(".hg-select-chevron")

    sel.wait_for(state="visible")
    assert sel.is_visible()
    assert chevron.is_visible()
    assert chevron.evaluate("el => getComputedStyle(el).pointerEvents") == "none"

    # Light theme flat shadcn styling (never native auto/menulist)
    page.evaluate('() => window.__selectTestHost.setTheme("light")')
    light_styles = sel.evaluate(
        """el => {
          const cs = getComputedStyle(el);
          return {
            appearance: cs.appearance,
            backgroundColor: cs.backgroundColor,
            backgroundImage: cs.backgroundImage,
            borderTopStyle: cs.borderTopStyle,
            borderTopWidth: cs.borderTopWidth,
            borderRadius: cs.borderRadius
          };
        }"""
    )
    assert light_styles["appearance"] in ("none", "base-select")
    assert light_styles["backgroundColor"] == "rgb(255, 255, 255)"
    assert light_styles["backgroundImage"] == "none"
    assert light_styles["borderTopStyle"] == "solid"
    assert light_styles["borderTopWidth"] == "1px"
    input_radius = page.locator("#field-propagate_layers").evaluate(
        "el => getComputedStyle(el).borderRadius"
    )
    assert light_styles["borderRadius"] == input_radius
    assert float(light_styles["borderRadius"].removesuffix("px")) > 0

    # Dark theme flat shadcn styling
    page.evaluate('() => window.__selectTestHost.setTheme("dark")')
    dark_styles = sel.evaluate(
        """el => {
          const cs = getComputedStyle(el);
          return {
            backgroundColor: cs.backgroundColor,
            color: cs.color
          };
        }"""
    )
    assert dark_styles["backgroundColor"] == "rgb(28, 25, 23)"
    assert dark_styles["color"] == "rgb(250, 250, 249)"

    # Interactive selection, customized count, and save payload
    sel.select_option("offset_propagate")
    badge = page.locator("#badge-customized-count")
    assert badge.is_visible()
    assert badge.inner_text() == "1 customized"

    page.locator("#btn-save").click()
    saved_list = page.evaluate("() => window.__savedSelectPayloads")
    assert len(saved_list) == 1
    assert saved_list[0]["m82_resync_mode"] == "offset_propagate"

    # Read-only disabling syncs select disabled state and dims custom chevron
    page.evaluate("() => window.__selectTestHost.setReadOnly(true)")
    assert sel.is_disabled()
    assert chevron.evaluate("el => getComputedStyle(el).opacity") == "0.45"


def test_header_brand_icon_renders_in_light_and_dark_themes(page, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    page.add_init_script(
        """
        (function () {
          var themeCb = null;
          window.orca = {
            getContext: function () {
              return { scope: "global", readOnly: false, hasPresetOverride: false };
            },
            getConfig: function () { return {}; },
            saveConfig: function () {},
            restoreDefaults: function () {},
            onConfig: function (cb) { cb({}); },
            onTheme: function (cb) { themeCb = cb; }
          };
          window.__iconTestHost = {
            setTheme: function (t) { if (themeCb) themeCb(t); }
          };
        })();
        """
    )
    ui_file = tmp_path / "ui_icon.html"
    ui_file.write_text(render_config_ui(), encoding="utf-8")
    page.goto(ui_file.as_uri())

    icon = page.locator(".hg-header-brand .hg-brand-icon")
    assert icon.is_visible()
    box = icon.bounding_box()
    assert box is not None
    assert box["width"] >= 30 and box["height"] >= 30

    paths = icon.locator("path")
    assert paths.count() == 6

    # Verify Light theme fills
    page.evaluate('() => window.__iconTestHost.setTheme("light")')
    assert paths.nth(0).evaluate("el => getComputedStyle(el).fill") == "rgb(0, 136, 122)"
    assert paths.nth(2).evaluate("el => getComputedStyle(el).fill") == "rgb(17, 90, 86)"

    # Verify Dark theme fills
    page.evaluate('() => window.__iconTestHost.setTheme("dark")')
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
    page,
    browser,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    page.add_init_script(
        """
        (function () {
          var themeCb = null;
          window.orca = {
            getContext: function () {
              return { scope: "global", readOnly: false, hasPresetOverride: false };
            },
            getConfig: function () { return {}; },
            saveConfig: function () {},
            restoreDefaults: function () {},
            onConfig: function (cb) { cb({}); },
            onTheme: function (cb) { themeCb = cb; }
          };
          window.__badgeTestHost = {
            setTheme: function (t) { if (themeCb) themeCb(t); }
          };
        })();
        """
    )
    ui_file = tmp_path / "ui_default_badges.html"
    ui_html = render_config_ui()
    ui_file.write_text(ui_html, encoding="utf-8")
    page.goto(ui_file.as_uri())

    page.locator("#advanced-details > summary").click()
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

    page.evaluate('() => window.__badgeTestHost.setTheme("light")')
    light_styles = [tuple(item) for item in badges.evaluate_all(style_script)]
    assert set(light_styles) == {("rgb(240, 253, 244)", "rgb(187, 247, 208)", "rgb(22, 101, 52)")}

    page.evaluate('() => window.__badgeTestHost.setTheme("dark")')
    dark_styles = [tuple(item) for item in badges.evaluate_all(style_script)]
    assert set(dark_styles) == {("rgb(22, 101, 52)", "rgb(21, 128, 61)", "rgb(240, 253, 244)")}

    # Verify standalone @media (prefers-color-scheme: dark) fallback without window.orca
    dark_ctx = browser.new_context(color_scheme="dark")
    try:
        dark_pg = dark_ctx.new_page()
        dark_pg.goto(ui_file.as_uri())
        dark_pg.locator("#advanced-details > summary").click()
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
