# HullGuard Custom HTML Configuration UI Page

- **Author:** Garrick Cheung
- **Status:** Implemented
- **Date:** 2026-12-10

> **Note (Superseded Sections):** [`docs/designs/config-ui-build-architecture.md`](config-ui-build-architecture.md) supersedes this specification's **External Frontend Build Tooling** non-goal, its zero-build-tooling wheel packaging steps, and its naive `"http://"` substring offline-hygiene test rule. The visual design specification previously at `docs/designs/DESIGN.md` has moved to [`docs/designs/visual/DESIGN.md`](visual/DESIGN.md), and live design tokens now reside in [`ui/src/styles/globals.css`](../../ui/src/styles/globals.css).

---

## Overview

HullGuard is an OrcaSlicer `2.5.0-dev+` post-processing plugin that mitigates the Benchy hull line by attenuating internal solid-infill flow on sparse-to-solid transition layers. Today, users configure HullGuard through OrcaSlicer's default raw JSON text editor in the Plugins dialog and preset plugin dialogs.

This design adds a self-contained, offline HTML/CSS/JS configuration page via OrcaSlicer's `has_config_ui()` / `get_config_ui()` capability hook, removes the redundant `enable_flow_attenuation` setting (leaving 13 active fields), and adds a semantic config migration path for deprecated keys. The page exposes three primary controls (`enabled`, `solid_flow_mult`, `propagate_layers`) with plain-English descriptions and places the remaining 10 settings in a collapsed **Advanced** section (with `target_solid_types` and `excluded_surface_types` labeled as expert/caution fields). It validates all inputs live before enabling **Save**, follows OrcaSlicer's live light/dark theme via injected `--orca-*` CSS variables, adapts to global vs. preset scope (including read-only presets), and provides a reversible **Restore Defaults** / **Reset Preset Override** action.

## The Problem

OrcaSlicer's default plugin JSON editor creates four friction points for HullGuard users:

1. **No inline explanation of settings:** Users must check external docs or source code to recall what each of the 14 fields changes on a physical print (for example, how `propagate_layers` interacts with `enable_graduated_flow_decay`, or why `preserve_top_backing_layer` exists).
2. **Delayed validation failures:** Invalid edits (such as `0.60` for `solid_flow_mult`, `1.5` for `propagate_layers`, or placing `"Top surface"` in both `target_solid_types` and `excluded_surface_types`) are saved without warning in the raw JSON editor and fail later during slicing with `orca.PluginResult.RecoverableError` (an OrcaSlicer host failure result that leaves the G-code unmodified).
3. **Everyday tuning clutter:** Most users only adjust `enabled`, `solid_flow_mult`, and `propagate_layers` between test prints, yet the raw JSON editor displays all settings equally—including detection thresholds, `M82` resync options, debug comments, and internal slicer feature-type lists.
4. **Upgrade breakage from removed keys:** Because `HullGuardConfig.from_mapping()` rejects unrecognized keys to catch typos, users upgrading from older versions (`v0.0.2`) who still have removed keys (such as `enable_speed_smoothing`) in their saved config hit `RecoverableError` on slice until they manually edit their JSON. Meanwhile, `enable_flow_attenuation` duplicates `enabled` now that outer-wall speed smoothing has been removed.

## Goals

- **Guided Everyday Tuning:** Show `enabled`, `solid_flow_mult`, and `propagate_layers` as primary controls with plain-English explanations of their physical print effect, while keeping the remaining 10 fields inside a collapsed **Advanced** section.
- **Expert/Caution Field Safeguards:** Keep `target_solid_types` and `excluded_surface_types` editable inside **Advanced**, visually separated with a caution notice so users only edit them when they understand OrcaSlicer's `;TYPE:` / `; FEATURE:` names.
- **Live Client-Side Validation Parity:** Validate every field type, inclusive bound, and cross-field rule (case-insensitive disjointness between `target_solid_types` and `excluded_surface_types`) live as the user edits, keeping **Save** disabled until all inputs are valid.
- **Single Source of Truth for Validation Bounds:** Keep machine-enforced field defaults, bounds, and choices in [`src/hullguard/config.py`](../../src/hullguard/config.py) and UI presentation copy in `src/hullguard/config_ui.py` (enforced 1:1 against `HullGuardConfig` fields by unit test), preventing field-metadata and bound drift between Python and the UI.
- **Semantic Config Cleanup & Migration:** Remove redundant `enable_flow_attenuation`, fold `enable_flow_attenuation: false` into `enabled: false` before dropping it in `migrate_config()`, apply `migrate_config()` in both [`src/hullguard/orca_plugin.py`](../../src/hullguard/orca_plugin.py) and [`src/hullguard/cli.py`](../../src/hullguard/cli.py) while keeping `HullGuardConfig.from_mapping()` fail-closed on unrecognized keys, and strip both deprecated and unrecognized keys in the UI with a visible banner on load and save.
- **Offline, Zero-Dependency & Host-Themed UI:** Render self-contained HTML/CSS/JS with zero external network, CDN, or npm dependencies, following OrcaSlicer's live `--orca-*` theme variables and `data-orca-theme` attribute across macOS, Windows, and Linux WebViews while preserving strict `orca`-free isolation for core modules.
- **Scope-Aware Restore & Read-Only Safety:** Respect `window.orca.getContext()` (`{scope, readOnly, hasPresetOverride}`): disable editing on read-only presets, offer in-memory **Restore Defaults** with inline **Undo** in the Plugins dialog, and offer **Reset Preset Override** (calling `window.orca.restoreDefaults()`) in preset dialogs.

## Non-Goals

- **Visual G-Code or Flow-Ramp Charts:** No interactive layer-by-layer preview plots or charts in this iteration.
- **Preset Quick-Select Buttons:** No built-in profile presets (e.g., "PLA Benchy", "Aggressive").
- **External Frontend Build Tooling:** No npm, bundler, React/Vue, or external CSS/JS libraries; the package remains a pure-Python `.whl` with zero runtime dependencies.
- **Worker-Thread UI Calls:** `execute(ctx)` runs on OrcaSlicer's slicing worker thread and will never invoke `orca.host.ui` or WebView calls.

## Open Questions

None. All host bridge (`window.orca`), theme injection (`--orca-*`), preset scope (`getContext()`), and asset-packaging contracts were verified against OrcaSlicer's `orca-plugins` skill and `resources/web/dialog/js/plugin-config-ui.js`.

## Critical User Journeys (CUJs)

### CUJ 1: Everyday Flow Tuning Between Test Prints

- **Given:** HullGuard is installed in OrcaSlicer `2.5.0-dev+` with default settings (`enabled: true`, `solid_flow_mult: 0.90`, `propagate_layers: 2`).
- **When:** The user opens HullGuard's Config tab in OrcaSlicer's Plugins dialog, reads the plain-English descriptions of `solid_flow_mult` and `propagate_layers`, changes `solid_flow_mult` to `0.85` and `propagate_layers` to `1`, and clicks **Save**.
- **Then:** The **Advanced** section remains collapsed throughout, no validation errors appear, `window.orca.saveConfig(payload)` sends the updated plain JS object, `window.orca.onConfig(cb)` confirms the persisted state, and a status message confirms the settings are saved.

### CUJ 2: Preventing Invalid Configuration Before Slicing

- **Given:** The user opens HullGuard's Config UI and expands the **Advanced** section.
- **When:** The user enters `0.50` for `solid_flow_mult` (below `0.75`) or adds `"Top surface"` into `target_solid_types` (colliding with `excluded_surface_types`).
- **Then:** Inline error messages immediately identify the bound violation or overlapping feature name on the affected inputs, an error-count badge appears on the **Advanced** section header, and the **Save** button is disabled until every invalid input is corrected.

### CUJ 3: Upgrading From an Older Config With Deprecated or Unrecognized Keys

- **Given:** A user upgrading from `v0.0.2` or `v0.0.3` has `{"enable_speed_smoothing": false, "enable_flow_attenuation": false, "solid_flow_mult": 0.85}` in their saved plugin config (or CLI `--config` JSON file).
- **When:** (a) The user slices a model or runs the CLI without opening the Config UI, or (b) opens the Config UI and clicks **Save**.
- **Then:** (a) `migrate_config()` folds `enable_flow_attenuation: false` into `enabled: false`, drops `enable_speed_smoothing` and `enable_flow_attenuation`, and runs without error (respecting the user's disabled intent); (b) in the Config UI, a non-blocking banner lists the migrated/stripped keys (including the `enabled: false` fold), marks the form dirty so **Save** is enabled, and clicking **Save** persists the cleaned 13-field config.

### CUJ 4: Scope-Aware Restore Defaults, Undo & Read-Only Presets

- **Given:** The user opens HullGuard's Config UI in (a) the Plugins dialog with customized Primary and **Advanced** values (`"N customized"` badge shown on collapsed **Advanced**), (b) an editable preset dialog with an active preset override (`scope === "preset"`, `hasPresetOverride === true`), or (c) a read-only system preset (`readOnly === true`).
- **When:** In (a) the user clicks **Restore Defaults**, then clicks **Undo** before saving (or edits a field, which dismisses **Undo**); in (b) the user clicks **Reset Preset Override**; in (c) the user views the page.
- **Then:** In (a) **Restore Defaults** resets form inputs in memory without calling `saveConfig()`, shows `"Defaults loaded — click Save to apply [Undo]"`, and **Undo** restores prior form values (dismissing automatically if any input is edited); in (b) **Reset Preset Override** calls `window.orca.restoreDefaults()` to drop the preset override and refreshes via `onConfig(cb)`; in (c) all inputs and action buttons are disabled with a read-only notice.

### CUJ 5: Hidden Error or Disabled State Visibility

- **Given:** The user's saved config has `enabled: false`, `solid_flow_mult: 1.00`, an out-of-range value, or a wrong JSON type (e.g., `{"target_solid_types": "Internal solid infill"}`) inside an **Advanced** field edited manually in JSON.
- **When:** The user opens the Config UI.
- **Then:** If HullGuard is inactive (`enabled: false` or `solid_flow_mult === 1.00`), a top status notice makes that immediately visible; if any loaded **Advanced** field fails type or range validation, the **Advanced** section auto-expands with its error badge visible so **Save** is never disabled without a visible cause.

## Technical Plan (Architecture)

### 1. Component Boundaries & Host Isolation

HullGuard keeps all core modules strictly isolated from `orca` (Python `>=3.12` standard library only). The custom UI adds one pure-stdlib Python module (`src/hullguard/config_ui.py`) and one static HTML asset (`src/hullguard/assets/config_ui.html`), while [`src/hullguard/orca_plugin.py`](../../src/hullguard/orca_plugin.py) remains the only module importing `orca`.

```mermaid
flowchart LR
    subgraph OrcaHost["OrcaSlicer 2.5.0-dev+ Host"]
        Dialog["Plugins / Preset Dialog WebView"]
        Bridge["window.orca Bridge & Theme Injector"]
        Worker["Slicing Worker Thread (psGCodePostProcess)"]
    end

    subgraph PluginAdapter["src/hullguard/orca_plugin.py (only orca import)"]
        HookUI["HullGuardCapability.has_config_ui() / get_config_ui()"]
        HookExec["HullGuardCapability.execute(ctx) -> _load_config()"]
    end

    subgraph Core["Pure-Python Core (stdlib only)"]
        UIMod["config_ui.py (UI_FIELD_META, build_ui_schema, render_config_ui)"]
        Asset["assets/config_ui.html"]
        Cfg["config.py (HullGuardConfig, DEPRECATED_CONFIG_KEYS, migrate_config)"]
        CLI["cli.py (--config)"]
        Pipe["pipeline.py + rewriter.py + inspector.py"]
    end

    Dialog -- "loads HTML" --> HookUI --> UIMod
    UIMod -- "importlib.resources read" --> Asset
    UIMod -- "validation bounds & defaults" --> Cfg
    Dialog -- "getConfig / saveConfig / restoreDefaults / onConfig / onTheme" --> Bridge
    Worker --> HookExec -- "migrate_config() + from_mapping()" --> Cfg
    CLI -- "migrate_config() + from_mapping()" --> Cfg
    HookExec --> Pipe
```

### 2. Core Schema & Semantic Migration ([`src/hullguard/config.py`](../../src/hullguard/config.py))

- **Separation of Concerns:** Keep [`src/hullguard/config.py`](../../src/hullguard/config.py) focused strictly on data, validation, and migration—no HTML copy or layout tiers live in `config.py`.
- **13 Active Fields (removing `enable_flow_attenuation`):** `HullGuardConfig` retains its existing compact validation constants (`_FLOAT_BOUNDS`, `_INT_BOUNDS`, `_BOOL_FIELDS`, `_TUPLE_FIELDS`, `_NON_EMPTY_TUPLE_FIELDS`, `_VALID_RESYNC_MODES`) minus `enable_flow_attenuation`, and exposes a read-only `config_validation_metadata() -> dict[str, Any]` helper returning defaults (via `HullGuardConfig().to_dict()`), bounds, types, non-empty constraints, enum choices, cross-field rules, and `DEPRECATED_CONFIG_KEYS`.
- **Semantic Migration (`DEPRECATED_CONFIG_KEYS` & `migrate_config()`):**
  - `DEPRECATED_CONFIG_KEYS = frozenset({"enable_flow_attenuation", "enable_speed_smoothing", "max_z_speed_step_mm_s", "min_outer_wall_speed_mm_s", "min_speed_anchor_layer", "outer_wall_types"})`.
  - `migrate_config(raw: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]` returns a shallow copy without mutating `raw`:
    1. If `raw.get("enable_flow_attenuation") is False`, set `cleaned["enabled"] = False` (preserving disabled intent rather than silently re-enabling flow attenuation).
    2. Remove all keys in `DEPRECATED_CONFIG_KEYS` and return `(cleaned, sorted_removed_keys)`.
  - **Split Unknown-Key Policy:** `HullGuardConfig.from_mapping()` remains fail-closed on unrecognized keys by default (catching typos in programmatic calls and CLI configs). Both `orca_plugin._load_config()` and [`cli.py`](../../src/hullguard/cli.py) (`--config`) run `migrate_config()` before `from_mapping()` (with `cli.py` printing a deprecation note to `stderr` when keys are migrated), so legacy `v0.0.1`–`v0.0.3` configs upgrade without error while unrecognized keys still raise `ValueError` (mapped to `orca.PluginResult.RecoverableError` in the plugin and exit code `1` in the CLI).
- **Core Pipeline Cleanup:** [`pipeline.py`](../../src/hullguard/pipeline.py), [`rewriter.py`](../../src/hullguard/rewriter.py) (Pass-2 streaming G-code rewriter), and [`inspector.py`](../../src/hullguard/inspector.py) drop `cfg.enable_flow_attenuation` checks and rely on `cfg.enabled` and `cfg.solid_flow_mult < 1.0`. Update [`inspector.py`](../../src/hullguard/inspector.py) skip reason for `solid_flow_mult >= 1.0` to `"Flow multiplier is 1.0 (no attenuation)"`.

### 3. UI Presentation Schema, Static Asset & Safe Renderer (`src/hullguard/config_ui.py`, `src/hullguard/assets/config_ui.html`)

- **UI Presentation Metadata (`config_ui.py`):** Define `UI_FIELD_META` keyed by field name for all 13 fields (enforced 1:1 against `dataclasses.fields(HullGuardConfig)` by unit test):
  - **Primary (3):** `enabled`, `solid_flow_mult` (`step: 0.01` slider / `any` numeric), `propagate_layers` (`step: 1`).
  - **Advanced — Flow & Resync (4):** `attenuate_transition_bridges`, `preserve_top_backing_layer`, `enable_graduated_flow_decay`, `m82_resync_mode` (choice labels: `"local_g92"` → `"Local G92 resync (default)"`, `"offset_propagate"` → `"Propagate E offset"`).
  - **Advanced — Detection Thresholds (3):** `min_solid_e_mm` (`step: 0.5`), `solid_jump_ratio` (`step: 0.1`), `min_prev_sparse_e_mm` (`step: 0.1`).
  - **Advanced — Diagnostics (1):** `emit_debug_comments`.
  - **Advanced — Expert / Caution (2):** `target_solid_types`, `excluded_surface_types` (each carrying a `caution` notice explaining that modifying internal `;TYPE:` / `; FEATURE:` names can disable detection or affect visible surfaces).
- **Embedded JSON Wire Contract (`build_ui_schema()`):** Merges `config_validation_metadata()` with `UI_FIELD_META` into a JSON-serializable dict containing:
  - `schema_version: 1` (integer format version, avoiding circular imports of `hullguard.__version__` inside `config.py`).
  - `fields`: ordered list of 13 field dicts with list-serialized `default` and `choices` (`[{"value": ..., "label": ...}]` for enums), bounds (`min_val`, `max_val`, `step`), `allow_empty`, `tier`, `group`, `label`, `description`, and `caution`.
  - `cross_field_rules`: `[{"rule": "disjoint_casefold", "fields": ["target_solid_types", "excluded_surface_types"]}]`.
  - `deprecated_keys`: sorted list of `DEPRECATED_CONFIG_KEYS`.
- **Resource Loading & Escaping:** `render_config_ui(*, template_path: Path | None = None) -> str` reads the bundled template via `importlib.resources.files("hullguard").joinpath("assets/config_ui.html").read_text(encoding="utf-8")` cached in `_read_bundled_template()` with `@functools.lru_cache(maxsize=1)` (and accepts an optional keyword-only `template_path` override for tests), serializes `build_ui_schema()` with `json.dumps(...)`, escapes `<`, `>`, and `&` (`\u003c`, `\u003e`, `\u0026`), and replaces the `__HULLGUARD_SCHEMA_JSON__` placeholder inside `<script type="application/json" id="hullguard-schema">`.
- **Packaging Guarantee:** [`pyproject.toml`](../../pyproject.toml) sets `[tool.hatch.build.targets.wheel] packages = ["src/hullguard"]`, bundling `assets/config_ui.html` inside the wheel. [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) verifies `hullguard.render_config_ui()` succeeds from the freshly installed `.whl` on Linux, macOS, and Windows.

### 4. Client-Side Bridge, Validation Parity, Host Theming & UX Safeguards (`config_ui.html`)

- **Verified OrcaSlicer `window.orca` Bridge (`resources/web/dialog/js/plugin-config-ui.js`):**
  - OrcaSlicer prepends its bridge script and `<style id="orca-host-theme-vars">` before our HTML, so `window.orca` is synchronously available when our script runs.
  - **Read & Sync:** Register `window.orca.onConfig(cb)` (which fires immediately with the current plain JS object and again whenever the host persists a save or restore) and read `window.orca.getContext()` (`{scope, readOnly, hasPresetOverride}`). Defensively tolerate `null`/empty/string payloads if encountered in older or mock hosts; on malformed/non-object payloads, fall back to schema defaults, mark the form dirty, and display a recovery warning banner.
  - **Partial Merge & Migration on Load:** Merge valid partial objects over schema defaults. Apply the same semantic migration as `migrate_config()`: if `enable_flow_attenuation === false`, fold `enabled = false`, then strip all keys outside the 13 schema fields. If any keys were migrated or stripped, mark the form dirty (keeping **Save** enabled) and show a non-blocking banner listing the removed keys and any `enabled: false` fold.
  - **Write & Error UX:** Call `window.orca.saveConfig(payload)` passing a plain JS object containing the 13 validated fields (wrapped in `try/catch`). Disable **Save** while waiting for host confirmation via `onConfig(cb)` (re-enabling cleanly with an inline error banner and preserved form state if `saveConfig` throws).
  - **Read-Only & Scope-Aware Restore:**
    - If `context.readOnly === true`, disable all inputs, **Save**, and **Restore**, and show a read-only preset notice.
    - If `context.scope === "preset"`, label the restore button **"Reset Preset Override"** (disabled when `!context.hasPresetOverride`) and call `window.orca.restoreDefaults()` to drop the preset override.
    - Otherwise (Plugins dialog), **Restore Defaults** resets form inputs in memory without immediately calling `saveConfig()`, marks the form dirty, and shows `"Defaults loaded — click Save to apply [Undo]"`. Editing any field after clicking **Restore Defaults** immediately dismisses and invalidates the **Undo** snapshot (avoiding `window.confirm()`).
  - **Standalone Browser Preview Fallback:** When `typeof window.orca === "undefined"` (opening rendered HTML directly in a desktop browser for offline UI testing and Issue #4), attach an in-memory mock implementing `getConfig`, `saveConfig`, `restoreDefaults`, `getContext`, `onConfig`, and `onTheme`, and display a `"Standalone Preview Mode"` pill.
- **Client-Side Validation Parity (Fail-Closed):**
  - **Fail-Closed Schema Interpreter:** On initialization, verify every field `kind` and `cross_field_rules` entry in `#hullguard-schema` is recognized; if not, display a schema-mismatch error banner and keep **Save** disabled.
  - **Loaded Wrong-Type Protection:** Check each loaded field's JSON type before populating inputs (e.g., `typeof v === "boolean"` for `bool`, `Array.isArray(v)` for `str_list`, finite number for `int`/`float`, valid choice for `enum`). Wrong-type loaded values display safely as string representations with an inline validation error (auto-expanding **Advanced** if needed) instead of throwing or coercing `Boolean("false") === true`.
  - **Numeric Inputs:** Reject empty or whitespace-only strings before numeric parsing (preventing `Number("") === 0` from passing `min_prev_sparse_e_mm >= 0.0`). Use `type="text"` with `inputmode="numeric"` (`propagate_layers`, strict `^[+-]?\d+$` + inclusive `[min, max]`) and `inputmode="decimal"` (float fields, finite number + inclusive `[min, max]`), paired with a range slider (`step="0.01"`) for `solid_flow_mult` so valid 3-decimal floats like `0.875` are preserved without snapping and malformed inputs like `"1e2"` cannot hide behind `<input type="number">` `badInput`.
  - **String Lists (`target_solid_types`, `excluded_surface_types`):** Newline-delimited textarea; trim every line and filter out **all** empty/whitespace-only lines (`.map(s => s.trim()).filter(Boolean)`); reject empty result when `allow_empty === false`.
  - **Cross-Field Disjointness:** Live case-insensitive intersection check (`.toLowerCase()` matching OrcaSlicer's ASCII feature names) between `target_solid_types` and `excluded_surface_types`, flagging both inputs with the conflicting entry names.
  - **Save Button Gating:** Disabled whenever `readOnly === true` or any field/cross-field/schema error is active.
- **Layout, Safeguards & Accessibility:**
  - Header renders the embedded HullGuard vector brand icon (`.hg-header-brand`, `.hg-brand-icon` inline SVG) styled with theme-aware `--hg-brand-upper` / `--hg-brand-lower` tokens.
  - Every field row renders a uniform green `default: <value>` badge immediately beside the monospace field key badge (`.hg-default-badge`, styled with `--hg-default-badge-bg` / `--hg-default-badge-border` / `--hg-default-badge-fg`, added in [#22](https://github.com/GCheung55/HullGuard/issues/22)).
  - `m82_resync_mode` renders inside a `.hg-select-wrap` container with a custom SVG chevron (`.hg-select-chevron`) and progressive-enhancement `appearance: base-select` (`::picker(select)`, `::checkmark`) styling so light and dark dropdown menus match the host theme consistently.
  - Top status notice whenever `enabled === false` or `solid_flow_mult === 1.0`.
  - Collapsed `<details>` **Advanced** block showing a `"N customized"` pill when Advanced values differ from defaults, an `"N errors"` badge when any Advanced field is invalid, and auto-expansion if a loaded config contains an Advanced error.
  - **Expert / Caution** subsection inside **Advanced** visually highlighting `target_solid_types` and `excluded_surface_types` with the caution notice.
  - Standard accessibility attributes: explicit `<label for>`, `aria-describedby` linking descriptions/errors, `aria-invalid="true"` on invalid controls, and `aria-live="polite"` on status/error banners.
- **Host-Synced Dark/Light Theming (Zero `localStorage`):**
  - Style controls using OrcaSlicer's injected CSS variables with stone + teal light/dark fallbacks: `var(--orca-bg, #ffffff)`, `var(--orca-fg, #0c0a09)`, `var(--orca-muted, #79716b)`, `var(--orca-border, #e7e5e4)`, `var(--orca-accent, #00786f)`, `var(--orca-accent-fg, #f0fdfa)`, `var(--orca-font, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif)` (with dark-mode equivalents in `html[data-orca-theme="dark"]` and `@media (prefers-color-scheme: dark)`).
  - Use `html[data-orca-theme="dark"]` for semantic error/warning surface tints in OrcaSlicer (automatically updated live via `orca-host-theme-vars` and `onTheme(cb)`), with `@media (prefers-color-scheme: dark)` fallback only when `data-orca-theme` is unset (standalone browser preview). No `localStorage` access or manual theme switcher is needed.

## Alternatives Considered

### Alternative A: Keep OrcaSlicer's Default Raw JSON Editor

- **Pros:** Zero new UI code, zero WebView bridge surface area, and no client-side validation logic to maintain.
- **Cons:** Users have no inline description of what each parameter changes, rarely touched detection/debug settings clutter everyday tuning, and invalid values or removed legacy keys only fail during slicing with `RecoverableError`.
- **Reason for Rejection:** Users need inline explanations of each knob, a Primary vs. Advanced split, and live validation before slicing.

### Alternative B: Show All 13 Fields Flat Without a Collapsed Advanced Section

- **Pros:** Eliminates hidden-error and hidden-state concerns because every control is always visible.
- **Cons:** Forces users to scroll past detection thresholds (`min_solid_e_mm`, `solid_jump_ratio`, `min_prev_sparse_e_mm`), `M82` resync options, debug toggles, and internal slicer feature lists just to adjust `solid_flow_mult` or `propagate_layers`.
- **Reason for Rejection:** Everyday tuning should focus on `enabled`, `solid_flow_mult`, and `propagate_layers`, with all other settings collapsed under **Advanced** (mitigating hidden-error risks via the error-count badge and auto-expand behavior).

### Alternative C: Keep `enable_flow_attenuation` Alongside `enabled`

- **Pros:** Zero schema churn for existing `v0.0.1`–`v0.0.3` configs that contain `"enable_flow_attenuation": true`.
- **Cons:** Now that outer-wall speed smoothing has been removed, `enable_flow_attenuation` duplicates `enabled`, creating two redundant off switches in the UI and config.
- **Reason for Rejection:** Drop `enable_flow_attenuation` and handle older configs via semantic `migrate_config()` (folding `false` into `enabled: false`).

### Alternative D: Hardcode `target_solid_types` and `excluded_surface_types` (Remove From Config)

- **Pros:** Eliminates multi-line string-list parsing, trimming, non-empty validation, and cross-field disjointness checks from both Python config and the HTML UI.
- **Cons:** If OrcaSlicer renames its internal `;TYPE:` / `; FEATURE:` strings in a future release, users cannot override them without waiting for a new plugin build.
- **Reason for Rejection:** Keep both fields configurable inside **Advanced**, clearly marked as expert/caution fields so users only modify them when they understand slicer feature names.

### Alternative E: Inline HTML/CSS/JS Template String Inside `src/hullguard/config_ui.py`

- **Pros:** Guarantees packaging inside every wheel or zipapp without loading a separate `.html` file.
- **Cons:** Loses native editor syntax highlighting, linting, and formatting for HTML/CSS/JS and increases escaping mistakes in embedded JavaScript strings/regexes.
- **Reason for Rejection:** Package as a static asset (`src/hullguard/assets/config_ui.html`) loaded via `importlib.resources` (cached with `@functools.lru_cache(maxsize=1)`) and verified in the CI wheel install step.

### Alternative F: Allow Saving Invalid Values With a Soft Warning

- **Pros:** Soft warnings never block **Save**.
- **Cons:** Allowing invalid values to be saved defeats the goal of preventing slice-time `RecoverableError` failures.
- **Reason for Rejection:** Keep **Save** disabled until all validation errors are resolved.

### Alternative G: Use a Frontend Framework (React/Vue) or CDN Stylesheets

- **Pros:** Pre-built UI components and declarative state management.
- **Cons:** Violates HullGuard's offline, zero-runtime-dependency pure-Python `.whl` constraint and OrcaSlicer's opaque-origin WebView sandbox (no external network access).
- **Reason for Rejection:** The UI must work completely offline with zero external CSS/JS dependencies.

---

## Non-Functional Requirements

- **Offline & Zero External Dependencies:** Rendered HTML must contain zero external `http://` or `https://` URLs and zero protocol-relative URL attributes (`src="//..."`, `href="//..."`, `action="//..."`, `url(//...)`). Core modules (`config.py`, `config_ui.py`) must import only the Python `>=3.12` standard library and never import `orca`.
- **Security (XSS / Script Breakout Prevention):** Embedded schema JSON must escape `<`, `>`, and `&` as `\u003c`, `\u003e`, and `\u0026` before injection into `<script type="application/json">`. Client-side rendering must populate DOM nodes using `textContent` and `.value` rather than interpolating user config values into `innerHTML`.
- **Backward Compatibility & Rollout Safety:** Existing `v0.0.1`–`v0.0.3` configs containing `enable_flow_attenuation` or removed `v0.0.2` speed-smoothing keys must migrate without error at slice time and in CLI `--config` mode while preserving `enable_flow_attenuation: false` as `enabled: false`. Unrecognized keys still fail closed in `HullGuardConfig.from_mapping()`.
- **Cross-Platform WebView & Packaging Reliability:** Must function inside OrcaSlicer's opaque-origin sandboxed WebViews (WKWebView on macOS, WebView2 on Windows, WebKitGTK on Linux) without `window.confirm()`, `localStorage`, or network access. CI must verify `hullguard/assets/config_ui.html` is bundled inside the built `.whl` on Linux, macOS, and Windows.

---

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. [`src/hullguard/config.py`](../../src/hullguard/config.py) (Modify)

- **Type / Scope:** Core Python configuration schema, validation, and migration (stdlib only; no UI copy).
- **Proposed Changes:**
  - Remove `enable_flow_attenuation: bool = True` from `HullGuardConfig` and `_BOOL_FIELDS` (leaving 13 active fields).
  - Add `DEPRECATED_CONFIG_KEYS: frozenset[str]` containing `enable_flow_attenuation`, `enable_speed_smoothing`, `max_z_speed_step_mm_s`, `min_outer_wall_speed_mm_s`, `min_speed_anchor_layer`, and `outer_wall_types`.
  - Add pure function `migrate_config(raw: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]`: copies `raw`; if `raw.get("enable_flow_attenuation") is False`, sets `cleaned["enabled"] = False`; strips all keys in `DEPRECATED_CONFIG_KEYS`; returns `(cleaned, sorted_removed_keys)`. Keep `HullGuardConfig.from_mapping()` fail-closed on unrecognized keys.
  - Add `config_validation_metadata() -> dict[str, Any]` returning machine-enforced defaults (`HullGuardConfig().to_dict()`), numeric bounds (`_FLOAT_BOUNDS`, `_INT_BOUNDS`), field kinds (`bool`, `int`, `float`, `enum`, `str_list`), `allow_empty` flags, enum choices (`sorted(_VALID_RESYNC_MODES)`), `cross_field_rules` (`[{"rule": "disjoint_casefold", "fields": ["target_solid_types", "excluded_surface_types"]}]`), and sorted `deprecated_keys`.

#### 2. `src/hullguard/assets/config_ui.html` (Create)

- **Type / Scope:** Static self-contained HTML5 + CSS + vanilla ES2020 JavaScript asset (zero external URLs, zero `localStorage`).
- **Proposed Changes:**
  - Embed `<script type="application/json" id="hullguard-schema">__HULLGUARD_SCHEMA_JSON__</script>` as the schema source and validate that all field `kind` and `cross_field_rules` types are supported (fail-closed if unknown).
  - Implement OrcaSlicer's `window.orca` bridge consumer (`getConfig`, `saveConfig(obj)`, `restoreDefaults()`, `getContext()`, `onConfig(cb)`, `onTheme(cb)`), plus an in-memory standalone mock with `"Standalone Preview Mode"` pill when `typeof window.orca === "undefined"`.
  - On `onConfig(cfg)` / load: merge partial objects over defaults, fold `enable_flow_attenuation === false` into `enabled = false`, strip deprecated/unrecognized keys (marking dirty + showing stripped-key banner), safely detect wrong JSON field types (auto-expanding **Advanced** with inline error instead of throwing/coercing), and apply `context.readOnly` disabling when true.
  - Render the header brand mark (`.hg-header-brand`, `.hg-brand-icon` SVG with `--hg-brand-upper`/`--hg-brand-lower`), Primary controls (`enabled`, `solid_flow_mult` synced slider + `inputmode="decimal"` text input with live relief %, `propagate_layers` `inputmode="numeric"` text input), uniform green `default: <value>` badges (`.hg-default-badge`) next to every field key, and a collapsed `<details>` **Advanced** section grouped into *Flow & Resync* (including custom `.hg-select-wrap` / `.hg-select-chevron` + `appearance: base-select` styling for `m82_resync_mode`), *Detection Thresholds*, *Diagnostics*, and *Expert / Caution* (`target_solid_types`, `excluded_surface_types` with caution notice), displaying `"N customized"` and `"N errors"` badges.
  - Implement live validation parity (reject empty numeric strings, strict `^[+-]?\d+$` for `int`, finite inclusive bounds for `float`, `.map(s => s.trim()).filter(Boolean)` for `str_list`, non-empty `target_solid_types`, live case-insensitive disjointness flagging both inputs), disabling **Save** while invalid, read-only, or in-flight, and surfacing inline save errors on throw.
  - Implement top disabled-state notice (`enabled === false` or `solid_flow_mult === 1.0`), scope-aware **Restore Defaults** (in-memory reset + inline **Undo** dismissed on any subsequent edit) vs. **Reset Preset Override** (`window.orca.restoreDefaults()`, disabled when `!hasPresetOverride`), ARIA attributes (`<label for>`, `aria-describedby`, `aria-invalid`, `aria-live="polite"`), XSS-safe DOM updates (`textContent` / `.value`), and styling via `--orca-bg`, `--orca-fg`, `--orca-muted`, `--orca-border`, `--orca-accent`, `--orca-accent-fg`, `--orca-font`, and `html[data-orca-theme="dark"]` (with `@media (prefers-color-scheme: dark)` fallback only when `data-orca-theme` is unset).

#### 3. `src/hullguard/config_ui.py` (Create)

- **Type / Scope:** Pure-stdlib Python UI metadata and renderer (zero `orca` imports).
- **Proposed Changes:**
  - Define `UI_FIELD_META` mapping all 13 field names to presentation metadata (`tier`, `group`, `label`, `description`, `caution`, `step`, and human-readable `choice_labels` for `m82_resync_mode`).
  - Implement `build_ui_schema() -> dict[str, Any]` merging `config_validation_metadata()` with `UI_FIELD_META` under `schema_version: 1` (integer) with list-serialized defaults and choices.
  - Implement `_read_bundled_template()` (decorated with `@functools.lru_cache(maxsize=1)`) using `importlib.resources.files("hullguard").joinpath("assets/config_ui.html").read_text(encoding="utf-8")`, and `render_config_ui(*, template_path: Path | None = None) -> str` loading the bundled asset by default (or `template_path` when supplied in tests), serializing `build_ui_schema()` via `json.dumps(...)`, escaping `<`, `>`, and `&` as `\u003c`, `\u003e`, and `\u0026`, and replacing `__HULLGUARD_SCHEMA_JSON__` (raising `RuntimeError` if placeholder is missing).

#### 4. [`src/hullguard/orca_plugin.py`](../../src/hullguard/orca_plugin.py) (Modify)

- **Type / Scope:** OrcaSlicer `2.5.0-dev+` plugin adapter (sole module importing `orca`).
- **Proposed Changes:**
  - On `HullGuardCapability`, add `has_config_ui(self) -> bool` returning `True` and `get_config_ui(self) -> str` returning `render_config_ui()`.
  - In `HullGuardCapability._load_config()`, call `migrated, _ = migrate_config(decoded)` before merging over `self.get_default_config()` and calling `HullGuardConfig.from_mapping(merged)` so legacy configs migrate without error while unrecognized keys still return `orca.PluginResult.RecoverableError`.

#### 5. [`src/hullguard/cli.py`](../../src/hullguard/cli.py), [`src/hullguard/pipeline.py`](../../src/hullguard/pipeline.py), [`src/hullguard/rewriter.py`](../../src/hullguard/rewriter.py), [`src/hullguard/inspector.py`](../../src/hullguard/inspector.py) (Modify)

- **Type / Scope:** Standalone CLI, core streaming pipeline, Pass-2 rewriter, and read-only inspector.
- **Proposed Changes:**
  - [`src/hullguard/cli.py`](../../src/hullguard/cli.py): run `migrate_config()` when loading `--config` JSON and print a concise deprecation notice to `stderr` if any deprecated keys were migrated (keeping unrecognized keys fail-closed with exit code `1`).
  - [`src/hullguard/pipeline.py`](../../src/hullguard/pipeline.py) and [`src/hullguard/rewriter.py`](../../src/hullguard/rewriter.py): remove `cfg.enable_flow_attenuation` guards (relying on `cfg.enabled` and `cfg.solid_flow_mult < 1.0`).
  - [`src/hullguard/inspector.py`](../../src/hullguard/inspector.py): remove `cfg.enable_flow_attenuation` checks and update the `solid_flow_mult >= 1.0` skip reason to `"Flow multiplier is 1.0 (no attenuation)"`.

#### 6. [`src/hullguard/__init__.py`](../../src/hullguard/__init__.py) (Modify)

- **Type / Scope:** Package public exports (minimal top-level surface).
- **Proposed Changes:**
  - Export `migrate_config` and `render_config_ui` in `__all__` (keeping internal validation/UI metadata helpers module-scoped in `hullguard.config` and `hullguard.config_ui`).

#### 7. [`tests/test_config.py`](../../tests/test_config.py), [`tests/test_config_ui.py`](../../tests/test_config_ui.py), [`tests/test_config_ui_browser.py`](../../tests/test_config_ui_browser.py), [`scripts/preview_config_ui.py`](../../scripts/preview_config_ui.py), [`tests/test_orca_plugin.py`](../../tests/test_orca_plugin.py), [`tests/test_pipeline_e2e.py`](../../tests/test_pipeline_e2e.py)

- **Type / Scope:** Unit, isolation, migration, HTML/schema, Playwright behavioral, preview CLI, and E2E tests.
- **Proposed Changes:**
  - [`tests/test_config.py`](../../tests/test_config.py): remove `enable_flow_attenuation` assertions; test `config_validation_metadata()` and `migrate_config()` (including semantic fold `{"enabled": True, "enable_flow_attenuation": False}` → `{"enabled": False}`, dropping all 6 `DEPRECATED_CONFIG_KEYS`, and keeping `from_mapping()` fail-closed on unrecognized keys).
  - [`tests/test_config_ui.py`](../../tests/test_config_ui.py): assert `UI_FIELD_META` keys match `dataclasses.fields(HullGuardConfig)` 1:1; verify `build_ui_schema()` JSON round-trip and `schema_version == 1`; verify `render_config_ui()` loads `assets/config_ui.html`, embeds valid JSON, escapes `<`/`>`/`&` as `\u003c`/`\u003e`/`\u0026`, contains zero `http://`/`https://` or protocol-relative HTML/CSS URLs, and references `--orca-bg`/`--orca-fg`.
  - [`tests/test_config_ui_browser.py`](../../tests/test_config_ui_browser.py): Playwright Chromium behavioral tests (`@pytest.mark.browser`, executed in the `ui-browser-tests` CI job) verifying live switches, `solid_flow_mult` slider/text sync, `default: <value>` badges, validation error banners and disabled Save gating, `Restore Defaults` + `Undo`, `Reset Preset Override`, read-only preset locking, light/dark themes, and `m82_resync_mode` selection.
  - [`scripts/preview_config_ui.py`](../../scripts/preview_config_ui.py): standalone browser preview launcher exposing `build_preview_html()` and CLI options (`--config`, `--scope`, `--read-only`, `--has-preset-override`, `--theme`, `--out`, `--no-open`).
  - [`tests/test_orca_plugin.py`](../../tests/test_orca_plugin.py): add `"hullguard.config_ui"` to `test_headless_isolation_without_orca()`; replace the removed `defaults["enable_flow_attenuation"]` assertion with `defaults["enabled"] is True`; assert `cap.has_config_ui() is True` and `"hullguard-schema" in cap.get_config_ui()`; test `_load_config()` migrating `v0.0.2`/`v0.0.3` configs (including `enable_flow_attenuation: False` → `SKIPPED`) while returning `RecoverableError` on unrecognized keys.
  - [`tests/test_pipeline_e2e.py`](../../tests/test_pipeline_e2e.py): verify CLI `--config` migrates legacy `enable_flow_attenuation` / `enable_speed_smoothing` keys with a `stderr` notice.

#### 8. [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) and [`docs/designs/initial-spec.md`](./initial-spec.md) (Modify)

- **Type / Scope:** Cross-platform CI wheel verification and repository spec sync.
- **Proposed Changes:**
  - [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml): extend the isolated wheel verification step to assert `"hullguard-schema" in hullguard.render_config_ui()` from the installed `.whl` on Linux, macOS, and Windows (authoritative proof that `assets/config_ui.html` is packaged in the wheel).
  - [`docs/designs/initial-spec.md`](./initial-spec.md): sync `HullGuardConfig` (13 fields, `enable_flow_attenuation` removed, `migrate_config()` added) and document `has_config_ui()` / `get_config_ui()`.

### Verification Plan

- **Unit, Behavioral & Integration Tests:** Run `.venv/bin/python scripts/dev.py test` (runs `pytest` + CLI `--verify-idempotent` smoke test) and `.venv/bin/python -m pytest -v tests/test_config_ui_browser.py` (Playwright Chromium suite in `ui-browser-tests`); all tests must pass with 0 failures.
- **Browser Preview Helper:** Render and inspect offline states locally via `.venv/bin/python scripts/preview_config_ui.py --no-open --out <path.html>` (using `--config`, `--scope`, `--read-only`, `--has-preset-override`, `--theme`).
- **Wheel Asset Packaging:** Run `.venv/bin/python scripts/dev.py build` and verify in an isolated temporary venv (`uv pip install --python <venv_python> --no-deps --offline dist/hullguard-<ver>-py3-none-any.whl`) that `import hullguard; assert "hullguard-schema" in hullguard.render_config_ui()` succeeds outside the repo without `orca`.
- **Static Offline & Escaping Check:** Automated assertions in `tests/test_config_ui.py` verifying zero external/protocol-relative HTML/CSS URLs, proper `\u003c`/`\u003e`/`\u0026` escaping, and 1:1 `UI_FIELD_META` field parity.
- **Manual Visual & Host Verification:**
  1. Open rendered HTML in a desktop browser (standalone preview mode) to verify Primary/Advanced layout, live validation, Restore Defaults + Undo (and Undo dismissal on edit), `"N customized"` pill, dark/light media fallback, and Expert/Caution notice.
  2. Install the rebuilt `.whl` in OrcaSlicer `2.5.0-dev+`, test Plugins dialog config save/reopen, preset dialog override & **Reset Preset Override**, read-only system preset disabling, live dark/light theme switch (`--orca-*`), and slicing with a legacy `v0.0.2` config (`enable_speed_smoothing` + `enable_flow_attenuation: false`).

---

*Drafted with EGM*
