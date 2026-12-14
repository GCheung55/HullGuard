---
name: hullguard-config-ui
description: >-
  Modify, preview, and behaviorally verify HullGuard's offline HTML Config UI
  (`src/hullguard/assets/config_ui.html` and `src/hullguard/config_ui.py`). Use
  when editing Config UI layout, styling, theme tokens, validation rules,
  controls, or UI tests in HullGuard.
---

# HullGuard Offline Config UI & Browser Testing

## Architecture & Constraints
- The Config UI is a **100% offline, self-contained HTML/CSS/JS** document in `src/hullguard/assets/config_ui.html`, rendered by `hullguard.config_ui.render_config_ui()` with zero external CDN/network assets.
- Layout structure: 3 primary tuning controls (`enabled`, `solid_flow_mult`, `propagate_layers`) up front, 10 calibration/diagnostic/expert fields inside a collapsed **Advanced Settings** section, uniform default-value badges (`default: <value>`) next to field names, live validation blocking **Save**, and light/dark theme support.
- Design tokens and specs live under `docs/designs/` (`custom-config-ui.md`, `DESIGN.md`, `globals.css`).

## Local Preview Workflow
Use the built-in preview launcher to visually inspect all dialog states in a local browser without restarting OrcaSlicer:

```bash
.venv/bin/python scripts/preview_config_ui.py \
  --scope global \
  --theme light
```

Useful flags for checking every state:
- `--scope global|preset` (Global Plugins dialog vs. Per-preset override dialog)
- `--has-preset-override` (Preset override footer & reset control)
- `--read-only` (Read-only system preset state)
- `--theme light|dark` (Light and dark WebView themes)
- `--config <path.json>` (Test custom or legacy migrated configs)

## Known WebView & DOM Pitfalls to Guard Against
- **Toggle switches:** Clicking any boolean switch must update both `aria-checked` and visual track/thumb state synchronously (avoid stale DOM/CSS attribute sync).
- **Text + range slider pairs (`solid_flow_mult`):** Keep text input listeners synchronized directly with the companion range slider without prematurely snapping valid 3-decimal entries while typing.
- **Native `<select>` controls (`m82_resync_mode`):** Style consistently across light and dark WebViews (custom SVG chevron and `base-select` progressive enhancement).
- **Security:** Prevent `</script>` breakout or DOM XSS when serializing schema/config JSON into the HTML template.

## Verification Steps
1. **Behavioral browser tests (preferred over HTML substring checks):**
   Run Playwright Chromium tests whenever editing HTML/CSS/JS behavior:
   ```bash
   .venv/bin/python -m pytest -v tests/test_config_ui_browser.py
   ```
   *(If `playwright` is not installed in the local `.venv`, run `uv sync --group dev --group ui` or verify the `ui-browser-tests` CI job on the PR.)*
2. **Full unit + idempotency suite:**
   ```bash
   .venv/bin/python scripts/dev.py test
   ```
3. **Isolated wheel asset check (without `orca`):**
   Build with `.venv/bin/python scripts/dev.py build` and verify in a fresh venv that `import hullguard` succeeds without `orca` and `'hullguard-schema' in hullguard.render_config_ui()`.
