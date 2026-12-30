---
name: hullguard-config-ui
description: >-
  Modify, preview, and behaviorally verify HullGuard's offline HTML Config UI
  (`ui/` and `src/hullguard/config_ui.py`, compiling
  `src/hullguard/assets/config_ui.html`). Use when editing Config UI layout,
  styling, theme tokens, validation rules, controls, or UI tests in HullGuard.
---

# HullGuard Offline Config UI & Browser Testing

## Architecture & Constraints
- UI source files live in `ui/` (`ui/src/styles/globals.css`, `ui/src/lib/`, `ui/src/components/`, `ui/src/App.tsx`) and compile via Vite + `vite-plugin-singlefile` into the gitignored **100% offline, self-contained** `src/hullguard/assets/config_ui.html` (`< 512 KB` uncompressed budget), rendered by `hullguard.config_ui.render_config_ui()`.
- Offline hygiene is enforced by Biome `noRestrictedGlobals` (no `localStorage`, `sessionStorage`, `fetch`, `XMLHttpRequest`), `html.parser.HTMLParser` URL checks in `tests/test_config_ui.py`, and Playwright request interception.
- Layout structure: 3 primary tuning controls (`enabled`, `solid_flow_mult`, `propagate_layers`) up front, 10 calibration/diagnostic/expert fields inside a collapsed **Advanced Settings** section (Radix `Collapsible`), uniform default-value badges (`default: <value>`) next to field names, live validation blocking **Save**, and light/dark theme support.
- Design tokens and specs live in `ui/src/styles/globals.css` (live compiled source of truth), `docs/designs/visual/DESIGN.md`, `docs/designs/config-ui-build-architecture.md`, and `docs/designs/custom-config-ui.md`.
- Node.js `>= 22` is required for building and testing `ui/`. Use the cross-platform wrappers in `scripts/dev.py`:
  - `.venv/bin/python scripts/dev.py ui-install` (`npm --prefix ui ci`)
  - `.venv/bin/python scripts/dev.py ui-dev` (`vite build --watch`)
  - `.venv/bin/python scripts/dev.py ui-build` (compile `src/hullguard/assets/config_ui.html`)
  - `.venv/bin/python scripts/dev.py ui-check` (Biome lint/format, `tsc --noEmit`, Vitest, and single-file build)

## Local Preview Workflow
Use the built-in preview launcher (which auto-compiles `config_ui.html` via `ensure_ui_built()`) to visually inspect all dialog states in a local browser without restarting OrcaSlicer:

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
- **Toggle switches:** Clicking any boolean switch must update both `aria-checked` and visual track/thumb state synchronously. In Tailwind v4, `translate-x-*` compiles to the standalone `translate` property instead of `transform`—keep explicit `[transform:translateX(...)]` classes on the `<Switch>` thumb so WebView animations and computed-transform checks stay consistent.
- **External `window.orca.onConfig` pushes:** React 19 batches state updates asynchronously; keep post-mount `bridge.onConfig(...)` dispatches wrapped in `flushSync` in `ui/src/App.tsx` so synchronous host callbacks (such as `setReadOnly()`) commit immediately.
- **Text + range slider pairs (`solid_flow_mult`):** Keep text input listeners synchronized directly with the companion range slider without prematurely snapping valid 3-decimal entries while typing.
- **Radix `Select` controls (`m82_resync_mode`):** Style the Radix `Select` popup consistently across light and dark WebViews using `--popover` / `--popover-foreground` / `--border` tokens and verify popup visibility inside Chromium tests.
- **Security:** Prevent `</script>` breakout or DOM XSS when serializing schema/config JSON into the HTML template.

## Verification Steps
1. **UI lint, typecheck, Vitest unit tests, and single-file build:**
   ```bash
   .venv/bin/python scripts/dev.py ui-check
   ```
2. **Behavioral Playwright Chromium tests (build the HTML first when running standalone `pytest`):**
   ```bash
   .venv/bin/python scripts/dev.py ui-build && .venv/bin/python -m pytest -v tests/test_config_ui_browser.py
   ```
   *(If `playwright` is not installed in the local `.venv`, run `uv sync --group dev --group ui` or verify the `ui-browser-tests` CI job on the PR.)*
3. **Full Python unit + idempotency suite:**
   ```bash
   .venv/bin/python scripts/dev.py test
   ```
4. **Isolated wheel build & verification (without `orca`):**
   ```bash
   .venv/bin/python scripts/dev.py build --verify
   ```
