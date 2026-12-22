# HullGuard Config UI Build Architecture Migration

- **Author:** Garrick Cheung
- **Status:** Proposed
- **Date:** 2026-12-16 (Updated 2026-12-21 after EGM Goldfish review)

---

## Overview

HullGuard ships an offline HTML configuration page (`src/hullguard/assets/config_ui.html`) rendered inside OrcaSlicer `2.5.0-dev+` WebViews via `HullGuardCapability.has_config_ui()` and `get_config_ui()`. That page currently lives as a single hand-edited 2,400-line file (`88,417` bytes measured) containing all markup, CSS custom properties, layout rules, validation logic, and `window.orca` bridge handling, alongside separate design-token files (`docs/designs/globals.css` and `docs/designs/DESIGN.md`).

This design migrates UI authoring to a dedicated `ui/` workspace (`ui/package.json`) built with Vite, React, TypeScript, Tailwind CSS v4, shadcn/ui (Radix-backed primitives), Biome, and `vite-plugin-singlefile`. The compiled single-file HTML (`src/hullguard/assets/config_ui.html`) is gitignored rather than committed to Git; it is generated during builds and tests via a Hatchling custom build hook (`hatch_build.py`), `scripts/dev.py` wrappers, a single CI build job passing the compiled artifact downstream, and Node.js 22 steps in `.github/workflows/release.yml`. This design moves `docs/designs/globals.css` to `ui/src/styles/globals.css` as the live compiled stylesheet, and moves `docs/designs/DESIGN.md` to `docs/designs/visual/DESIGN.md` with duplicated token tables removed (retaining design intent, WebView invariants, and Stitch—the UI design generation tool—prompts).

This design supersedes the build-time "No external frontend build tooling / React / npm" Non-Goal, the zero-build-tooling wheel packaging steps, and the naive `"http://" not in rendered.lower()` offline-check rule recorded in [custom-config-ui.md](./custom-config-ui.md). Every runtime constraint for end users remains unchanged: the distributed `.whl` is pure Python with zero Python runtime dependencies, zero Node.js requirement at runtime, and zero external network requests when rendered.

## The Problem

Maintaining HullGuard's Config UI as one monolithic HTML file creates three recurring maintenance issues:

1. **Design token drift across duplicate files:** `docs/designs/globals.css` declared OKLCH shadcn/ui tokens, `docs/designs/DESIGN.md` repeated converted hex and `rgba` values, and `src/hullguard/assets/config_ui.html` maintained a third hand-converted inline `<style>` copy. Manual OKLCH-to-hex/`rgba` conversion caused silent divergence (dark-mode border opacity shifting from `0.10` to `0.12`, input border opacity shifting from `0.15` to `0.16`, and `#bb4d00` in `DESIGN.md` vs. `#973c00` live `--hg-caution-ink` in `config_ui.html`).
2. **Low maintainability and high edit friction in a 2,400-line single file:** CSS, HTML templates, `window.orca` bridge wrappers, schema validation, state management, and DOM mutation code live in one file with no static type checking, linting, or component boundaries. Changing one control requires scrolling across unrelated sections and hand-updating imperative DOM code.
3. **Hand-rolled desktop WebView controls:** Re-implementing accessible toggles, sliders, and styled `<select>` dropdowns in raw HTML/CSS/JS produced recurring UI bugs: switch state desync in [#11](https://github.com/GCheung55/HullGuard/issues/11), `solid_flow_mult` slider/input sync in [#12](https://github.com/GCheung55/HullGuard/issues/12), and light/dark `<select>` styling inconsistencies in [PR #18](https://github.com/GCheung55/HullGuard/pull/18).

## Goals

- **Single compiled source of truth for design tokens:** Move `docs/designs/globals.css` to `ui/src/styles/globals.css` and compile it directly into `src/hullguard/assets/config_ui.html` so no manual OKLCH-to-hex/`rgba` conversion or duplicate CSS variable list exists.
- **Modular, linted, and type-checked UI source:** Split the 2,400-line file into small TypeScript/React components and domain modules (bridge, schema, validation) using stock shadcn/ui components for the 8 controls rendered by the form, enforced by `tsc --noEmit` and Biome (`@biomejs/biome`), without adding form frameworks such as TanStack Form.
- **Zero generated UI blobs in Git:** Gitignore `src/hullguard/assets/config_ui.html` and generate it during wheel/sdist builds (`hatch_build.py`), local test/build commands (`scripts/dev.py`), and CI/release workflows so Git history avoids minified HTML diffs (estimated `~200–350 KB` per UI PR) and merge conflicts.
- **Preserve the offline single-file runtime contract:** Continue packaging one self-contained `src/hullguard/assets/config_ui.html` inside the `.whl` containing the `__HULLGUARD_SCHEMA_JSON__` placeholder, zero external asset URLs or network requests, zero `localStorage` or `window.confirm()` calls, zero Python runtime dependencies, zero runtime Node.js dependency, live `--orca-*` variable overrides, and `data-orca-theme` light/dark switching.
- **Isolate Node.js files under `ui/` with root wrappers:** Keep `package.json`, `package-lock.json`, `biome.json`, `vite.config.ts`, `tsconfig.json`, and `node_modules/` inside `ui/`, and expose thin `scripts/dev.py` wrappers from the repository root.
- **Deduplicate visual documentation:** Move `docs/designs/DESIGN.md` to `docs/designs/visual/DESIGN.md`, remove duplicated token/pixel tables now owned by code, and retain design principles, OrcaSlicer WebView constraints, and Stitch generation prompts.
- **Maintain behavioral parity with clear test ownership:** Verify pure TypeScript domain logic (`ui/src/lib/`) with Vitest + V8 coverage (`python` and `ui` Codecov flags), keep Python contract and offline-hygiene assertions in `tests/test_config_ui.py`, verify end-to-end UI, CSS, portal, and `scripts/preview_config_ui.py` behavior in `tests/test_config_ui_browser.py` (Playwright Chromium), and preserve all preview CLI flags.

## Non-Goals

- **Changing `HullGuardConfig` schema or Python runtime contracts:** All 13 fields, bounds, `migrate_config()` semantics, `build_ui_schema()` (the Python helper in `config_ui.py` that serializes field metadata into the HTML schema payload), and `orca_plugin.py` hooks remain unchanged.
- **Adding new UI features or screens:** No preset pickers, G-code layer plots, or new settings are added in this migration.
- **Introducing TanStack libraries or client-side routing:** Plain React state plus a validation module handle the 13-field form; TanStack Form/Router/Query/Start are excluded.
- **Placing `package.json` at the repository root:** Node tooling stays confined to `ui/` so the repository root remains a Python-only package layout.
- **Requiring Node.js at runtime for OrcaSlicer plugin users or `.whl` consumers:** Node.js is a build-time/contributor requirement only; end users installing the wheel need only OrcaSlicer's embedded Python `>=3.12`.
- **Supporting pre-Tailwind-v4 WebView engines:** Browsers older than Chrome 111 / Safari 16.4 / WebKitGTK 2.42 are outside the supported target baseline for OrcaSlicer `2.5.0-dev+`.

## Open Questions

None. All review decisions (build-time generation with single-job CI artifact passing, `2B-lite` stock shadcn/ui components with Tailwind v4 targeting `Chrome 111+ / Safari 16.4+ / WebKitGTK 2.42+`, dual-flag Codecov with pure-logic Vitest, moving `DESIGN.md` to `docs/designs/visual/DESIGN.md`, `vite build --watch` for `ui-dev`, `#973c00` light-mode `--hg-caution-ink`, and **`Advanced Settings`** section label) are resolved below.

## Critical User Journeys (CUJs)

### CUJ 1: Updating a Design Token Without Manual Conversion or Drift

- **Given:** A maintainer wants to adjust a color, opacity, or radius token used across the Config UI.
- **When:** The maintainer edits the token once in `ui/src/styles/globals.css` and runs `scripts/dev.py ui-dev` (`vite build --watch`), `scripts/dev.py ui-build`, or `scripts/dev.py test`.
- **Then:** The newly generated `src/hullguard/assets/config_ui.html` reflects the updated token across light and dark modes with zero manual OKLCH-to-hex edits, zero edits to `docs/designs/visual/DESIGN.md`, and zero compiled HTML diffs in `git status`.

### CUJ 2: Editable Setup, Source Build, and Wheel Packaging

- **Given:** A contributor clones the repo cleanly and runs `uv sync --group dev`, installs Node dependencies (`scripts/dev.py ui-install`), and builds a distribution (`uv build` or `uv build --wheel`).
- **When:** Hatchling executes `hatch_build.py`.
- **Then:** `uv sync --group dev` succeeds without Node.js (editable builds skip Vite), `uv build --wheel` and `uv build` (`sdist` -> `wheel`) emit and bundle `src/hullguard/assets/config_ui.html` via Hatchling `artifacts` (reusing the packaged HTML when building a wheel from an unpacked `sdist`), and `scripts/dev.py verify-wheel` confirms `hullguard.render_config_ui()` loads the bundled HTML offline inside an isolated venv without `orca` or Node.js on `PATH`.

### CUJ 3: Catching UI Lint, Type, Logic, Build, and E2E Regressions in CI

- **Given:** A contributor modifies components, validation logic, or CSS in `ui/` and opens a pull request.
- **When:** GitHub Actions runs `ui-build-and-test`, `test-and-build` (across Linux, macOS, and Windows), and `ui-browser-tests`.
- **Then:** `ui-build-and-test` runs Biome, `tsc --noEmit`, Vitest (`ui/src/lib/` + V8 coverage), and compiles `src/hullguard/assets/config_ui.html` once, uploading it as a workflow artifact. Both `test-and-build` and `ui-browser-tests` download that artifact and run with `HULLGUARD_SKIP_UI_BUILD=1`—avoiding Node.js setup in 10 CI jobs while verifying Python contracts, wheel packaging, and Playwright Chromium E2E tests.

### CUJ 4: Using the Compiled Config UI Offline Inside OrcaSlicer

- **Given:** An OrcaSlicer `2.5.0-dev+` user installs the HullGuard `.whl` and opens HullGuard's global Config tab or a per-preset override dialog (editable or read-only) in either light or dark theme.
- **When:** The user toggles switches, drags or types `solid_flow_mult`, expands **Advanced Settings**, triggers validation errors, clicks **Restore Defaults** / **Undo** or **Reset Preset Override**, and clicks **Save**.
- **Then:** The single-file React/shadcn UI renders offline with zero outbound network requests, honors OrcaSlicer's `--orca-*` theme variables and `data-orca-theme`, blocks **Save** with inline errors on invalid inputs, surfaces legacy migration notices while folding deprecated keys, and keeps all controls disabled in read-only presets.

## Technical Plan (Architecture)

### 1. Build-Time Generation vs. Runtime Packaging

`src/hullguard/assets/config_ui.html` is a gitignored build artifact compiled from `ui/` during local builds/tests (`hatch_build.py` and `scripts/dev.py`), once in CI (`ui-build-and-test`, passed as a workflow artifact to `test-and-build` and `ui-browser-tests`), and during releases (`.github/workflows/release.yml`). End users installing the distributed `.whl` receive the compiled single-file HTML inside the wheel with zero Node.js or external Python runtime dependencies.

```mermaid
flowchart LR
    subgraph Authoring["ui/ Workspace (Node.js build/dev dependency)"]
        CSS["src/styles/globals.css (OKLCH tokens + --orca-* bridge)"]
        Comp["React + TypeScript + 8 stock shadcn/ui components"]
        Logic["lib/schema.ts, validation.ts, orcaBridge.ts"]
        Entry["ui/index.html (__HULLGUARD_SCHEMA_JSON__ placeholder)"]
        Quality["Biome (lint + format + restricted globals) + tsc + Vitest"]
        Vite["Vite + Tailwind v4 + LightningCSS + vite-plugin-singlefile"]
    end

    subgraph Build["Build & Packaging Seam"]
        Hook["hatch_build.py (skips editable; builds sdist/wheel)"]
        DevPy["scripts/dev.py (ui-* wrappers + SHA-256 freshness check)"]
        Asset["src/hullguard/assets/config_ui.html (gitignored build artifact)"]
        CIArt["CI artifact (built once in ui-build-and-test)"]
        Wheel["dist/hullguard-<ver>-py3-none-any.whl + sdist"]
    end

    subgraph Runtime["Runtime & Verification (Node-free wheel)"]
        PyUI["src/hullguard/config_ui.py (importlib.resources + schema injection)"]
        Plug["src/hullguard/orca_plugin.py (has_config_ui / get_config_ui)"]
        Preview["scripts/preview_config_ui.py (local browser preview)"]
        PyUnit["tests/test_config_ui.py (schema parity & HTMLParser URL scan)"]
        PyE2E["tests/test_config_ui_browser.py (Python Playwright Chromium E2E)"]
        Orca["OrcaSlicer 2.5.0-dev+ WebView (Chrome 111+ / Safari 16.4+ / WebKitGTK 2.42+)"]
    end

    CSS --> Vite
    Comp --> Vite
    Logic --> Vite
    Entry --> Vite
    CSS --> Quality
    Comp --> Quality
    Logic --> Quality
    Hook --> Vite
    DevPy --> Vite
    Vite -- "LF-normalized single HTML" --> Asset
    Asset --> CIArt
    CIArt --> PyUnit
    CIArt --> PyE2E
    Asset --> Wheel
    Asset --> PyUI
    PyUI --> Plug --> Orca
    PyUI --> Preview
    PyUI --> PyUnit
    PyUI --> PyE2E
    Preview --> PyE2E
```

### 2. Directory Layout, Biome & `scripts/dev.py` Wrappers

All Node.js configuration and dependencies stay confined under `ui/`:

```text
ui/
├── package.json              # React, 4 Radix deps, cva, lucide-react, Vite, Tailwind v4, Biome, Vitest
├── package-lock.json         # Deterministic npm lockfile for CI (npm ci)
├── .npmrc                    # ignore-scripts=true to block install-time lifecycle scripts
├── biome.json                # Linter (TS, JSX, Hooks, a11y, restricted globals) + formatter
├── components.json           # shadcn/ui CLI config pointing to src/styles/globals.css
├── tsconfig.json             # Strict TypeScript compiler settings (noEmit)
├── vite.config.ts            # Single-file build, Tailwind v4, LightningCSS, Vitest node config
├── index.html                # <html lang="en"> and #hullguard-schema placeholder
└── src/
    ├── main.tsx              # Mounts React root after </head> preview bootstrap runs
    ├── App.tsx               # Top-level state reducer, banners, sections, sticky footer
    ├── styles/
    │   └── globals.css       # Moved from docs/designs/globals.css (single token source)
    ├── lib/
    │   ├── schema.ts         # Schema parsing + thin DOM reader for #hullguard-schema
    │   ├── validation.ts     # Pure 13-field validation, migration, counts, badge formatters
    │   ├── orcaBridge.ts     # Typed window.orca adapter + in-memory preview fallback
    │   └── utils.ts          # shadcn cn() helper (clsx + tailwind-merge)
    ├── components/
    │   ├── ui/               # 8 stock shadcn/ui components (switch, slider, select,
    │   │                     # collapsible, badge, button, input, textarea; no alert.tsx)
    │   ├── BrandIcon.tsx     # 6-path inline SVG reading --hg-brand-upper/lower
    │   ├── Banners.tsx       # Migration, inactive, read-only, undo, and error banners
    │   ├── FieldRow.tsx      # Label, key badge, green default badge, inline error
    │   ├── PrimarySection.tsx
    │   ├── AdvancedSection.tsx # Includes Expert/Caution feature-type fields
    │   └── Footer.tsx        # Sticky footer with scope-aware Reset/Restore + Save
    └── __tests__/            # Vitest unit specs for ui/src/lib/ only (no jsdom)
```

- **Biome (`ui/biome.json`):** Single Rust binary (`@biomejs/biome`) covering TypeScript, JSX, React Hooks, accessibility rules, restricted global bans (`fetch`, `XMLHttpRequest`, `sendBeacon`, `localStorage`, `confirm` in `ui/src/`), JSON, and CSS formatting (with `tailwindDirectives: true`). `.pre-commit-config.yaml` remains Python-only (`ruff` / `mypy`); JS checks run in `scripts/dev.py ui-check` and CI `ui-build-and-test`.
- **`scripts/dev.py` wrappers & hash-based freshness:** Exposes `ui-install`, `ui-dev` (`vite build --watch`), `ui-build`, `ui-test`, `ui-lint`, and `ui-check`. `ensure_ui_built()` computes a deterministic SHA-256 hash over watched `ui/` inputs so file edits, deletions, lockfile updates, and branch switches trigger rebuilds accurately while honoring `HULLGUARD_SKIP_UI_BUILD=1` when `config_ui.html` already exists.
- **`scripts/preview_config_ui.py`:** Unconditionally calls `ensure_ui_built()` before `render_config_ui()`, keeping every existing CLI flag intact.

### 3. Hatchling Build Hook & Single-File Bundling

- **Editable & PEP 517 `sdist -> wheel` lifecycle (`hatch_build.py`):**
  - Skips Vite when `version == "editable"` so `uv sync --group dev` and `pip install -e .` succeed on fresh clones before Node dependencies are installed.
  - Builds and packages `src/hullguard/assets/config_ui.html` on `sdist` and `wheel` targets (declared in Hatchling `artifacts` for both targets).
  - Skips Vite when `config_ui.html` already exists and either `HULLGUARD_SKIP_UI_BUILD=1` is set or the build is running from an unpacked `sdist` without `ui/node_modules`. Otherwise, fails fast with an actionable error if `npm` or `ui/node_modules` is missing rather than attempting network installs.
  - `src/hullguard/config_ui.py` raises an actionable error pointing to `scripts/dev.py ui-build` if `config_ui.html` is absent (for example, when invoking bare `pytest` on a fresh clone).
- **HTML shell contract (`ui/index.html`):** Keeps `<html lang="en">`, `<script type="application/json" id="hullguard-schema">__HULLGUARD_SCHEMA_JSON__</script>` in `<head>`, and `<script type="module" src="/src/main.tsx"></script>` in `<body>`. Existing `RuntimeError` guards in `scripts/preview_config_ui.py` (`build_preview_html()`) and end-to-end execution in `tests/test_config_ui_browser.py` verify tag preservation and preview-bootstrap execution ordering (no extra Vite hook needed; `<script type="module">` is deferred relative to classic `<head>` scripts per HTML spec).
- **Single-file compilation:** `vite-plugin-singlefile` inlines all CSS and JS into one LF-normalized `src/hullguard/assets/config_ui.html` with source maps disabled.

### 4. Design Tokens, WebView CSS Target & Host Theme Bridging

- **Single token source:** Move `docs/designs/globals.css` to `ui/src/styles/globals.css`, pruning unused shadcn template variables (`--chart-*`, `--sidebar*`), migrating HullGuard-only semantic tokens (`--hg-accent-*`, `--hg-error*`, `--hg-caution-*`, `--hg-switch-*`, `--hg-slider-*`) from `src/hullguard/assets/config_ui.html`, and standardizing light-mode `--hg-caution-ink` on `#973c00`.
- **Tailwind v4 baseline target:** Target `Chrome 111+ / Safari 16.4+ / WebKitGTK 2.42+` via LightningCSS `browserslistToTargets`. Those engines support `@property`, `color-mix()`, and `oklch()` natively, so stock shadcn/ui opacity utilities compile without manual class rewrites. Because OKLCH stays un-downleveled, Playwright color assertions compare resolved colors rather than hardcoded `rgb(...)` strings for OKLCH-backed tokens.
- **Host theme bridging & dark-mode precedence:** Wrap base and accent tokens in OrcaSlicer host variables (`--orca-bg`, `--orca-fg`, `--orca-muted`, `--orca-border`, `--orca-accent`, `--orca-accent-fg`, `--orca-font`) so injected `<style id="orca-host-theme-vars">` overrides fallbacks live. Scope dark overrides to both `html[data-orca-theme="dark"]` and `@media (prefers-color-scheme: dark) { html:not([data-orca-theme]) { ... } }`, and set `html[data-orca-theme="light"] { color-scheme: light; }` so OrcaSlicer's live `onTheme("light")` call overrides OS dark mode.

### 5. Component & State Architecture (8 Stock shadcn/ui Components, No TanStack Form)

- **Domain & bridge modules (`ui/src/lib/`):** Isolate DOM/`window` access inside thin entrypoints in `schema.ts` and `orcaBridge.ts` so validation, migration, schema checking, and bridge logic run directly under Node in Vitest. `App.tsx` owns the typed `useReducer` state, subscribes to `onConfig` / `onTheme`, and auto-expands **Advanced Settings** when loaded fields contain errors.
- **Component set (`2B-lite`):** Install only the 8 stock shadcn/ui components rendered by the form (`switch`, `slider`, `select`, `collapsible`, `badge`, `button`, `input`, `textarea`; omit unused `alert.tsx`), retaining `class-variance-authority`, `clsx`, `tailwind-merge`, and `lucide-react` so future `npx shadcn add` additions stay aligned with upstream CLI output.
- **WebView portal safety & accessibility:** Configure Radix `SelectContent` with `position="popper"`, collision padding, and a portal container inside `#root` so constrained OrcaSlicer dialog WebViews do not clip or misplace the dropdown menu. Pair `<label htmlFor="field-solid_flow_mult">` on the numeric input with `aria-labelledby` on the Radix `SliderThumb` (since Radix renders `<span role="slider">`, which is not HTML-labelable via `for=`).
- **Field grouping:** Keep the 3 everyday controls in `PrimarySection.tsx` and the remaining 10 controls (including the **Expert / Caution** feature-type subsection) in `AdvancedSection.tsx`, matching the field tiers defined in [custom-config-ui.md](./custom-config-ui.md).

### 6. Testing, Offline Hygiene & CI/Release Integration

- **JS domain unit tests & coverage (`ui/src/__tests__/`):** Run Vitest in `environment: "node"` for `ui/src/lib/` (`schema.ts`, `validation.ts`, `orcaBridge.ts`) with `@vitest/coverage-v8` emitting `ui/coverage/lcov.info`. Exclude UI rendering from Vitest—no `jsdom` or React Testing Library duplication.
- **Python contract & structural offline hygiene (`tests/test_config_ui.py`):** Retain `UI_FIELD_META` (field metadata mapping in `config_ui.py`) parity, `build_ui_schema()`, script escaping, missing-placeholder `RuntimeError`, and `orca`-free import assertions. Enforce `< 512 KB` (`524,288` bytes) uncompressed HTML size (measured `~447 KB` uncompressed / `~144 KB` gzipped). Because production `react-dom` embeds W3C XML namespace constants (`http://www.w3.org/...`) and `https://react.dev/errors/` error-message strings inside `<script type="module">`, replace the raw `"http://"` substring check with `html.parser.HTMLParser`-scoped scanning of HTML element attributes and `<style>` blocks for external or protocol-relative URLs, paired with source-level Biome restricted-global bans in `ui/src/`.
- **Playwright Chromium E2E (`tests/test_config_ui_browser.py`):** Remains the single behavioral UI suite verifying real `hullguard.render_config_ui()` and `scripts/preview_config_ui.py` output across switches, bidirectional `solid_flow_mult` sync, Radix `Select` popup visibility and theme styling, Radix `Collapsible` auto-expand, legacy migration, Restore/Undo, Preset Override, read-only locking, brand SVG fills, uniform green `default: <value>` badges, and zero outbound `http://`/`https://` runtime requests via `page.on("request", ...)`.
- **Single-build CI artifact passing & dual-flag Codecov (`.github/workflows/ci.yml`, `codecov.yml`):**
  - `ui-build-and-test` (`ubuntu-latest`, Node 22) runs `npm --prefix ui ci`, Biome checks, `tsc --noEmit`, Vitest with V8 coverage, `npm --prefix ui run build`, uploads `ui/coverage/lcov.info` (`flags: ui`, with `CODECOV_TOKEN`), and uploads `src/hullguard/assets/config_ui.html` as a workflow artifact.
  - `test-and-build` (all 9 OS/Python jobs) and `ui-browser-tests` declare `needs: ui-build-and-test`, download the built HTML artifact, and run with `HULLGUARD_SKIP_UI_BUILD=1` (no Node.js installation in those 10 jobs). Python's `coverage.xml` upload uses `flags: python`.
  - `codecov.yml` (merged on `origin/main` via PR #49) gains path-scoped `python` (`src/hullguard/`) and `ui` (`ui/src/lib/`) flags with `carryforward: true`.
  - `release.yml` (`ubuntu-latest`) installs Node 22 and runs `npm --prefix ui ci` before `scripts/dev.py test`, then builds the wheel reusing the fresh HTML (`HULLGUARD_SKIP_UI_BUILD=1`).

### 7. Documentation Deduplication & Cross-Linking

- Move `docs/designs/DESIGN.md` to `docs/designs/visual/DESIGN.md`, delete duplicated OKLCH/hex/pixel token tables (pointing to `ui/src/styles/globals.css`), retain visual principles, WebView invariants, and Stitch prompts, and update both its internal relative links and inbound links across the repo.
- Move `docs/designs/globals.css` to `ui/src/styles/globals.css`.
- Update `CONTRIBUTING.md`, `RELEASE.md`, `README.md`, `CHANGELOG.md`, `docs/designs/initial-spec.md`, and `.agents/skills/hullguard-config-ui/SKILL.md` for Node.js `>=22`, `ui-install` / `ui-build` / `ui-check`, `mypy src scripts hatch_build.py`, `ui-build-and-test`, and `release.yml` steps.
- Add a top cross-link note in [custom-config-ui.md](./custom-config-ui.md) noting that this document supersedes its build-tooling non-goal, zero-build-tooling wheel packaging steps, and naive `"http://"` substring test rule.

## Alternatives Considered

### Alternative A: Modular Vanilla HTML/CSS/JS Partials Assembled by Python (Zero Node.js)

- **Pros:** Keeps the repository Python-only with zero npm dependencies, zero build-time Node.js requirement, a smaller output HTML file (`~88 KB` measured current baseline), and retains the single-line `"http://" not in rendered.lower()` assertion.
- **Cons:** Still requires hand-implementing and maintaining accessible switches, sliders, and custom light/dark dropdowns across desktop WebViews, and cannot consume shadcn/ui components or compile `globals.css` with Tailwind directly.
- **Reason for Rejection:** Does not eliminate hand-rolled WebView control maintenance or allow using shadcn/ui components and `globals.css` as a compiled stylesheet.

### Alternative B: TanStack Libraries (TanStack Start / Router / Query / Form)

- **Pros:** TanStack Form provides structured typed form state, dirty tracking, and validation abstractions.
- **Cons:** TanStack Start (SSR server), Router (multi-route apps), Query (HTTP fetching), and Table (data grids) do not fit an offline single-dialog WebView injected via `window.orca`. Even TanStack Form adds extra runtime bundle size and API surface for 13 flat config fields where a plain React reducer and `validation.ts` module mirror `HullGuardConfig`.
- **Reason for Rejection:** Unnecessary framework overhead for a single 13-field configuration dialog.

### Alternative C: Placing `package.json` and Node Tooling at the Repository Root

- **Pros:** Allows running `npm run dev` and `npx shadcn` directly from the repository root without `--prefix ui` or wrapper scripts.
- **Cons:** Mixes Node.js manifests, lockfiles, `node_modules/`, and build configs into the root of a Python package (`pyproject.toml`, `uv.lock`, `src/`, `tests/`), increasing root clutter and requiring extra exclusions across Python tooling.
- **Reason for Rejection:** Isolating Node files inside `ui/` with thin `scripts/dev.py` wrappers keeps the repository root focused on Python packaging.

### Alternative D: Hybrid shadcn/ui Styling Over Native `<select>`, `<input type="range">`, and `<details>`

- **Pros:** Smaller compiled HTML bundle (estimated `~40–60 KB` less JS), zero popover portal clipping risk inside constrained WebViews, and minimal selector changes in `tests/test_config_ui_browser.py`.
- **Cons:** Dropdown popup styling in dark mode still depends on each OS WebView's native `<select>` picker (`appearance: base-select` support is uneven across desktop WebKitGTK and WKWebView runtimes).
- **Reason for Rejection:** Radix-backed shadcn/ui primitives provide uniform light/dark dropdown styling and consistent ARIA keyboard behavior across desktop WebViews.

### Alternative E: Committing Compiled `src/hullguard/assets/config_ui.html` to Git

- **Pros:** Eliminates `hatch_build.py`, `HULLGUARD_SKIP_UI_BUILD`, `ensure_ui_built()` hash logic, `tests/test_hatch_build.py`, and Node setup in `release.yml`, keeping pure-Python `uv build` and `pytest` independent of Node.js.
- **Cons:** Adds minified single-line HTML diffs (estimated `~200–350 KB`) to every UI PR, risks merge conflicts across parallel UI branches, and requires strict cross-OS build determinism for CI freshness checks.
- **Reason for Rejection:** Gitignoring `src/hullguard/assets/config_ui.html`, fixing `hatch_build.py` for editable/`sdist` builds, and passing one built CI artifact downstream keeps Git history free of generated artifacts without duplicating Node builds across CI matrix jobs.

### Alternative F: Running All UI Tests in JS (`jsdom` + React Testing Library or JS Playwright)

- **Pros:** Consolidates UI tests under Node.js (`jsdom` gives fast feedback; JS Playwright could remove `playwright` from `pyproject.toml`).
- **Cons:** `jsdom` cannot verify real Tailwind v4 CSS, `prefers-color-scheme`, Radix portal positioning, SVG fills, or real network isolation, and duplicates flows already tested in `tests/test_config_ui_browser.py`. Moving Playwright to JS risks testing mocked `#hullguard-schema` fixtures instead of real `hullguard.render_config_ui()` and `scripts/preview_config_ui.py` output.
- **Reason for Rejection:** Pairing Node-environment Vitest unit tests for `ui/src/lib/` with the existing Python Playwright E2E suite avoids duplicate UI tests while preserving direct coverage of the Python-to-HTML seam.

### Alternative G: ESLint + Prettier, Oxlint (+ Oxfmt/Prettier), or `tsc --noEmit` Only

- **Pros:** ESLint + Prettier offers the broadest plugin ecosystem; Oxlint + Oxfmt provides fast Rust linting with built-in React/`jsx-a11y` rules; `tsc --noEmit` alone adds zero lint dependencies.
- **Cons:** `tsc` alone misses React Hook dependency bugs, JSX accessibility issues, restricted globals, and formatting; ESLint + Prettier adds ~6–8 devDependencies and two configs; Oxlint requires pairing with a second formatter.
- **Reason for Rejection:** Biome (`@biomejs/biome`) provides one fast binary and config (`ui/biome.json`) covering TypeScript, JSX, React Hooks, accessibility, restricted globals, and CSS/TS formatting.

## Risks & Mitigations

- **Build-time Node.js coupling & Linux-only CI UI build:** Under single-job CI artifact passing, `npm ci` and `hatch_build.py` execute on Ubuntu in CI, while macOS/Windows matrix jobs consume the artifact with `HULLGUARD_SKIP_UI_BUILD=1`. *Mitigation:* Cross-platform `npm` / `npm.cmd` resolution is unit-tested in `tests/test_hatch_build.py`, editable installs (`uv sync`) skip Vite, and releases build on Ubuntu.
- **WebView engine baseline (`Chrome 111+ / Safari 16.4+ / WebKitGTK 2.42+`):** Older un-updated Linux AppImages pinned to pre-2.42 WebKitGTK may ignore Tailwind v4 `color-mix()` / `@property` rules. *Mitigation:* Target matches OrcaSlicer `2.5.0-dev+`'s Evergreen WebView2, macOS 13.3+, and current Linux LTS WebKitGTK baselines; verify rendered dialogs manually on macOS/Windows/Linux pre-release.
- **Stale local `config_ui.html` with `HULLGUARD_SKIP_UI_BUILD=1`:** Setting `HULLGUARD_SKIP_UI_BUILD=1` manually skips hash validation and can package stale HTML. *Mitigation:* Flag is intended for CI/release steps after a verified build; local `scripts/dev.py test` and `preview_config_ui.py` run SHA-256 freshness checks whenever the flag is unset.
- **Cross-OS npm lockfile native binaries & lifecycle scripts:** A macOS-generated `ui/package-lock.json` can omit optional Linux/Windows native binaries (`@tailwindcss/oxide`, `lightningcss`, `@biomejs/biome`), and npm dependencies may declare install scripts. *Mitigation:* Set `ignore-scripts=true` in `ui/.npmrc` and validate `npm --prefix ui ci` in Ubuntu CI (`ui-build-and-test`); regenerate lockfiles cleanly with npm 10+ (Node 22) when adding dependencies.
- **Bundle size creep:** Future shadcn/ui or icon additions could bloat the offline HTML. *Mitigation:* Only 8 rendered shadcn/ui components are installed, `lucide-react` is tree-shaken, and `tests/test_config_ui.py` enforces `< 512 KB` (`524,288` bytes) uncompressed output (measured `~447 KB` uncompressed / `~144 KB` gzipped).

## Non-Functional Requirements

- **Offline Security & Network Isolation:** Compiled `src/hullguard/assets/config_ui.html` must trigger zero outbound `http://` or `https://` requests (verified by Playwright request interception in `tests/test_config_ui_browser.py`), contain zero external or protocol-relative URLs in HTML element attributes or `<style>` blocks (verified by `html.parser.HTMLParser` in `tests/test_config_ui.py`), and ban `localStorage`, `confirm`, `fetch`, `XMLHttpRequest`, and `sendBeacon` in `ui/src/` via Biome. Schema injection keeps `<`, `>`, and `&` escaped as `\u003c`, `\u003e`, and `\u0026`, and React renders config strings without `dangerouslySetInnerHTML`.
- **Cross-Platform Desktop WebView Compatibility:** Tailwind v4 + LightningCSS target `Chrome 111+ / Safari 16.4+ / WebKitGTK 2.42+`. Radix `SelectContent` portals inside `#root` with collision handling so compact OrcaSlicer dialog panes do not clip dropdown menus.
- **Bundle Size Budget:** Uncompressed `src/hullguard/assets/config_ui.html` stays under `512 KB` (`524,288` bytes; measured `~447 KB` uncompressed / `~144 KB` gzipped, well within OrcaCloud—OrcaSlicer's plugin hub—`100 MB` release limit), enforced in `tests/test_config_ui.py` with `build.sourcemap: false`.
- **Offline Build Safety & Rollback:** After `npm --prefix ui ci` installs `ui/node_modules`, `hatch_build.py` and `uv build --wheel --offline` run offline without network access; missing `ui/node_modules` fails immediately with an actionable message rather than attempting a network install. Because the Python runtime contract (`config.py`, `config_ui.py`, `orca_plugin.py`, and `#hullguard-schema`) is unchanged, rolling back requires only reverting the PR without migrating saved user configs.

---

## Detailed Implementation Plan

### Target Files to Create, Modify, Move, or Delete

#### 1. `ui/` Workspace Configuration (`ui/package.json`, `ui/package-lock.json`, `ui/.npmrc`, `ui/tsconfig.json`, `ui/vite.config.ts`, `ui/biome.json`, `ui/components.json`, `ui/index.html`) (Create)

- **Type / Scope:** Node.js 22 frontend workspace, build configuration, linter/formatter configuration, and HTML entry shell.
- **Proposed Changes:**
  - `ui/package.json` & `ui/package-lock.json`: Pin `"engines": { "node": ">=22" }`.
    - Runtime dependencies: `react`, `react-dom`, `@radix-ui/react-switch`, `@radix-ui/react-slider`, `@radix-ui/react-select`, `@radix-ui/react-collapsible`, `lucide-react`, `clsx`, `tailwind-merge`, `class-variance-authority`.
    - Dev dependencies: `vite`, `@vitejs/plugin-react`, `vite-plugin-singlefile`, `tailwindcss`, `@tailwindcss/vite`, `lightningcss`, `browserslist`, `typescript`, `@types/react`, `@types/react-dom`, `@biomejs/biome`, `vitest`, `@vitest/coverage-v8`.
    - Scripts: `"dev": "vite build --watch"`, `"build": "vite build"`, `"test": "vitest run"`, `"test:coverage": "vitest run --coverage"`, `"typecheck": "tsc --noEmit"`, `"lint": "biome lint ."`, `"format": "biome format --write ."`, `"format:check": "biome format ."`.
  - `ui/.npmrc`: Set `ignore-scripts=true`.
  - `ui/tsconfig.json`: Configure `strict: true`, `jsx: "react-jsx"`, `moduleResolution: "bundler"`, `noUnusedLocals: true`, `noUnusedParameters: true`, `noUncheckedIndexedAccess: true`, `noEmit: true`, and `@/*` -> `src/*`.
  - `ui/vite.config.ts`: Import `defineConfig` from `"vitest/config"`; enable `@vitejs/plugin-react`, `@tailwindcss/vite`, and `vite-plugin-singlefile`; set `css.transformer: "lightningcss"` and `css.lightningcss.targets: browserslistToTargets(browserslist(["chrome >= 111", "safari >= 16.4"]))`; set `build.sourcemap: false`, `build.cssCodeSplit: false`, `build.assetsInlineLimit: 100000000`; add a `closeBundle` hook reading `dist/index.html`, normalizing line endings to `\n`, and writing `../src/hullguard/assets/config_ui.html`; configure `test: { environment: "node", coverage: { provider: "v8", reporter: ["text", "lcov"], reportsDirectory: "coverage", include: ["src/lib/**/*.ts"], exclude: ["src/__tests__/**"] } }`.
  - `ui/biome.json`: Enable TypeScript, JSX, React Hooks, accessibility, and JSON lint/format rules; set `css.parser.tailwindDirectives: true`; enable `linter.rules.style.noRestrictedGlobals` banning `fetch`, `XMLHttpRequest`, `localStorage`, and `confirm` (plus `noRestrictedImports` / custom Biome rule banning `navigator.sendBeacon` in `src/`).
  - `ui/components.json`: Configure shadcn/ui CLI paths (`src/styles/globals.css`, `src/components/ui`, `src/lib/utils.ts`).
  - `ui/index.html`: Keep `<html lang="en">`, `<meta name="color-scheme" content="light dark" />`, and `<script type="application/json" id="hullguard-schema">__HULLGUARD_SCHEMA_JSON__</script>` in `<head>`, mounting `<div id="root"></div>` and `<script type="module" src="/src/main.tsx"></script>` in `<body>`.

#### 2. `ui/src/styles/globals.css` (Move from `docs/designs/globals.css` & Modify)

- **Type / Scope:** Single compiled design-token stylesheet.
- **Proposed Changes:**
  - Move `docs/designs/globals.css` to `ui/src/styles/globals.css` and remove unused `--chart-1`..`--chart-5` and `--sidebar*` template variables.
  - Add `@import "tailwindcss";`, `@theme inline` token bindings, and `@custom-variant dark` matching both `html[data-orca-theme="dark"]` and `@media (prefers-color-scheme: dark) { html:not([data-orca-theme]) { ... } }`.
  - Map OrcaSlicer host overrides as follows: `--background` -> `var(--orca-bg, ...)`, `--foreground` -> `var(--orca-fg, ...)`, `--muted-foreground` -> `var(--orca-muted, ...)`, `--border` -> `var(--orca-border, ...)`, `--primary` -> `var(--orca-accent, ...)`, `--primary-foreground` -> `var(--orca-accent-fg, ...)`, `--font-sans` -> `var(--orca-font, ...)`. Keep `--card`, `--popover`, `--input`, `--secondary`, `--muted`, `--accent`, `--destructive`, and `--ring` on their shadcn OKLCH values.
  - Declare `html[data-orca-theme="light"] { color-scheme: light; }`.
  - Migrate HullGuard-only semantic tokens from `src/hullguard/assets/config_ui.html` (prior to removal from Git) alongside `--hg-brand-*` and `--hg-default-badge-*`: `--hg-accent-hover`, `--hg-accent-tint`, `--hg-accent-ink`, `--hg-error`, `--hg-on-error`, `--hg-error-bg`, `--hg-caution-*` (standardizing light-mode `--hg-caution-ink` on `#973c00`), `--hg-switch-*`, and `--hg-slider-*` for both light and dark modes.

#### 3. `ui/src/lib/` (`schema.ts`, `validation.ts`, `orcaBridge.ts`, `utils.ts`) (Create)

- **Type / Scope:** TypeScript schema, validation, and host-bridge modules (no React/JSX dependencies; DOM and `window` access isolated to thin entrypoints in `schema.ts` and `orcaBridge.ts` so Vitest runs in `environment: "node"`).
- **Proposed Changes:**
  - `schema.ts`: Define `UiSchema`, `FieldSpec`, and `CrossFieldRule`; export `parseUiSchema(rawJson: string)` (validates `schema_version === 1`, fails closed if any field `kind` or `cross_field_rules` entry is unrecognized) plus a thin DOM reader `readSchemaFromDocument()`.
  - `validation.ts`: Implement `migrateLoadedConfig()` (fold `enable_flow_attenuation === false -> enabled = false`, strip deprecated/unknown keys, report removed keys), `detectWrongLoadedTypes()`, `validateField()`, `validateAllFields()` (strict integer `^[+-]?\d+$`, finite inclusive float bounds, empty-string rejection, newline trimming/filtering, non-empty `target_solid_types`, live case-insensitive `disjoint_casefold` overlap flagging both fields), `countAdvancedCustomized()`, `formatDefaultValue()` (`bool` -> `"true"`/`"false"`, `solid_flow_mult` -> `toFixed(2)`, integer-valued float -> `toFixed(1)`, lists -> `", "`-joined), and `formatFlowReliefBadge()` (`"invalid"` on empty/invalid `solid_flow_mult`, otherwise `"-10% flow"` / `"0% flow"` rounding matching `config_ui.html`).
  - `orcaBridge.ts`: Export `createOrcaBridge(hostWindow)` wrapping `window.orca` (`getContext`, `getConfig`, `saveConfig`, `restoreDefaults`, `onConfig`, `onTheme`) plus a mutable in-memory standalone fallback reading `window.__HULLGUARD_PREVIEW_CONFIG__` and `window.__HULLGUARD_PREVIEW_CONTEXT__` and invoking registered `onConfig` listeners on `saveConfig` / `restoreDefaults`. On malformed/non-object payloads (`null`, string, array) from `getConfig` / `onConfig`, fall back to defaults, mark dirty, and emit a recovery banner flag.
  - `utils.ts`: Export `cn(...)` combining `clsx` and `tailwind-merge`.

#### 4. `ui/src/components/` (`ui/*`, `BrandIcon.tsx`, `Banners.tsx`, `FieldRow.tsx`, `PrimarySection.tsx`, `AdvancedSection.tsx`, `Footer.tsx`), `ui/src/App.tsx`, `ui/src/main.tsx` (Create)

- **Type / Scope:** React + `2B-lite` stock shadcn/ui presentation components and reducer-driven application shell.
- **Proposed Changes:**
  - `ui/src/components/ui/`: Add the 8 stock shadcn/ui components rendered by the form (`switch.tsx`, `slider.tsx`, `select.tsx`, `collapsible.tsx`, `badge.tsx`, `button.tsx`, `input.tsx`, `textarea.tsx`; omit unused `alert.tsx`). Configure `SelectContent` to portal inside `#root` (`position="popper"`, collision padding), and attach `.hg-switch-thumb` to the Switch thumb and `.hg-select-chevron` to the Select trigger icon.
  - `BrandIcon.tsx`: Extract the 6-path `<svg viewBox="64 64 896 896">` from `docs/images/hullguard-icon.svg` / `src/hullguard/assets/config_ui.html` (before removing `config_ui.html` from Git) inside `.hg-header-brand` with class `.hg-brand-icon`, applying `--hg-brand-upper` to paths `0–1` and `--hg-brand-lower` to paths `2–5`.
  - `FieldRow.tsx`: Render `.hg-label-row` containing `<label>`, `<code class="hg-code">` field key badge, uniform green `.hg-default-badge[data-default-for="<name>"]` displaying `default: <value>`, helper description, control slot, and inline `#err-<name>` error line wired via `aria-describedby` and `aria-invalid`.
  - `PrimarySection.tsx`: Render the 3 primary controls (`enabled`, bidirectional `solid_flow_mult` numeric input `#field-solid_flow_mult` + Radix `SliderThumb` `#slider-solid_flow_mult` with `aria-labelledby` + `.hg-flow-badge`, and `propagate_layers`) per [custom-config-ui.md](./custom-config-ui.md).
  - `AdvancedSection.tsx`: Render the Radix `Collapsible` `#advanced-details` (`data-state="open"|"closed"`) triggered by `#advanced-details-trigger` (`aria-expanded`) titled **Advanced Settings**, displaying `#badge-customized-count` and `#badge-advanced-errors`, containing the remaining 10 controls including `#field-m82_resync_mode` (`role="combobox"`) and the **Expert / Caution** feature-type subsection (`target_solid_types`, `excluded_surface_types`).
  - `Banners.tsx`: Render `#banners-region` (`aria-live="polite"`) preserving exact tested banner text from `src/hullguard/assets/config_ui.html` (migration fold notice, `"enabled = false"`, `"Flow multiplier is 1.00"`, `"Defaults loaded"`, recovery/error notices) and placing `#btn-undo-restore` inside the `"Defaults loaded"` banner.
  - `Footer.tsx`: Render the sticky footer with `#badge-scope` (`Plugins Dialog`, `Preset Override`, `Read-Only Preset`), `#status-caption` (`Saved`, etc.), `#btn-restore` (**Restore Defaults** / **Reset Preset Override**), and `#btn-save`.
  - `App.tsx` & `main.tsx`: Manage state via a typed `useReducer`, subscribe to `orcaBridge.onConfig` and `orcaBridge.onTheme` (updating `document.documentElement.dataset.orcaTheme`), auto-expand **Advanced Settings** when loaded fields contain errors, dismiss `#btn-undo-restore` on any subsequent edit, and render without `dangerouslySetInnerHTML`.

#### 5. `ui/src/__tests__/` (`validation.test.ts`, `schema.test.ts`, `orcaBridge.test.ts`) (Create)

- **Type / Scope:** Node-environment Vitest unit tests scoped strictly to `ui/src/lib/` (UI/DOM behavior stays in `tests/test_config_ui_browser.py`).
- **Proposed Changes:**
  - `validation.test.ts`: Test every validation rule, integer/float bounds, empty-string rejection, case-insensitive overlap detection, legacy config migration fold, wrong-type detection, `formatDefaultValue()`, `formatFlowReliefBadge()`, and `countAdvancedCustomized()`.
  - `schema.test.ts`: Test `parseUiSchema()` valid schema v1, version mismatch, unrecognized field `kind`, and unrecognized `cross_field_rules` fail-closed errors.
  - `orcaBridge.test.ts`: Test standalone in-memory fallback, listener notifications on `saveConfig` / `restoreDefaults`, and malformed payload recovery.

#### 6. `hatch_build.py` (Create), `pyproject.toml` (Modify), `uv.lock` (Modify), `.gitignore` (Modify), `src/hullguard/config_ui.py` (Modify), `src/hullguard/assets/config_ui.html` (Remove from Git)

- **Type / Scope:** Python wheel/sdist packaging hook, dev dependency lockfile, missing-asset guard, and Git artifact exclusion.
- **Proposed Changes:**
  - `hatch_build.py`: Define `CustomBuildHook(BuildHookInterface)` importing `BuildHookInterface` from `hatchling.builders.hooks.plugin.interface`.
    - Return immediately when `version == "editable"` (keeps `uv sync --group dev` and `pip install -e .` Node-free).
    - Run for `self.target_name in {"sdist", "wheel"}`. Skip Vite if `config_ui.html` already exists and either `HULLGUARD_SKIP_UI_BUILD=1` is set or `ui/node_modules` is absent during a wheel build from an unpacked `sdist`.
    - Otherwise, require `ui/node_modules` (fail fast with an actionable error pointing to `scripts/dev.py ui-install` / `npm --prefix ui ci`) and invoke `shutil.which("npm")` with `["--prefix", str(ui_dir), "run", "build"]`.
  - `pyproject.toml` & `uv.lock`: Add `"hatchling>=1.24"` to `[dependency-groups].dev` and update `uv.lock` so `mypy src scripts hatch_build.py` and `tests/test_hatch_build.py` succeed after `uv sync --group dev`. Register `[tool.hatch.build.hooks.custom]` and add `artifacts = ["src/hullguard/assets/config_ui.html"]` under both `[tool.hatch.build.targets.wheel]` and `[tool.hatch.build.targets.sdist]`.
  - `src/hullguard/config_ui.py`: Raise an actionable `FileNotFoundError` pointing to `python scripts/dev.py ui-build` if `assets/config_ui.html` is absent (for example, bare `pytest` on a fresh clone).
  - `.gitignore`: Add `ui/node_modules/`, `ui/dist/`, `ui/coverage/`, and `src/hullguard/assets/config_ui.html`. Remove the tracked `src/hullguard/assets/config_ui.html` with `git rm`.

#### 7. `scripts/dev.py` and `scripts/preview_config_ui.py` (Modify)

- **Type / Scope:** Developer CLI wrappers and local UI preview launcher.
- **Proposed Changes:**
  - `scripts/dev.py`: Add `ensure_ui_built(repo_root)` computing a deterministic SHA-256 hash over sorted relative paths and contents of `ui/src/**/*`, `ui/index.html`, `ui/vite.config.ts`, `ui/tsconfig.json`, `ui/package.json`, and `ui/package-lock.json` (saved in gitignored `ui/dist/.build-input.sha256`). Skip when `HULLGUARD_SKIP_UI_BUILD=1` and `config_ui.html` exists, skip in minimal temp directories lacking `ui/package.json`, otherwise rebuild via `npm --prefix ui run build` when missing or hash differs (failing fast if `npm` or `ui/node_modules` is missing). Add subcommands `ui-install`, `ui-dev`, `ui-build`, `ui-test`, `ui-lint`, and `ui-check`. Invoke `ensure_ui_built()` at the start of `run_tests()`.
  - `scripts/preview_config_ui.py`: Unconditionally call `ensure_ui_built(REPO_ROOT)` before `render_config_ui()`, loading `scripts/dev.py` via `importlib.util.spec_from_file_location` (safe when `tests/test_config_ui_browser.py` loads `preview_config_ui.py` via `importlib` without `scripts/` on `sys.path`). Keep all existing CLI flags unchanged.

#### 8. `tests/test_config_ui.py`, `tests/test_config_ui_browser.py`, `tests/test_dev_script.py` (Modify) and `tests/test_hatch_build.py` (Create)

- **Type / Scope:** Python contract, offline hygiene, Playwright E2E, dev CLI, and build-hook tests.
- **Proposed Changes:**
  - `tests/test_config_ui.py`: Parse rendered HTML with `html.parser.HTMLParser` so external/protocol-relative URL checks (`src`, `href`, `action`, `srcset`, `formaction`, `poster`, `data`, `<link>`, and `<style>` `url(...)` / `@import`) ignore `<script type="module">` ReactDOM XML namespaces and error URLs; enforce `< 512 KB` (`524,288` bytes) uncompressed HTML size; and retain all schema parity, escaping, placeholder, missing-file error, and `--orca-*` assertions.
  - `tests/test_config_ui_browser.py`: Update interactions for the Radix-backed shadcn/ui primitives:
    - Collapsible: click `#advanced-details-trigger` and assert `#advanced-details` `data-state == "open"` / `aria-expanded == "true"` instead of `<details>.open`.
    - Slider: read `aria-valuenow` / `data-disabled` and drive via keyboard (`ArrowRight` / `ArrowLeft` / `Home` / `End`) or pointer drag instead of `.input_value()` / `.fill()` / `.is_disabled()` on `#slider-solid_flow_mult`.
    - Select: click `role="combobox"` (`#field-m82_resync_mode`), select via `role="option"`, assert open `role="listbox"` bounding box is visible within viewport in light and dark themes, check `data-disabled` + `.hg-select-chevron` opacity, and compare resolved colors rather than assuming `rgb(...)` for OKLCH-backed styles.
    - Add `page.on("request", ...)` verification asserting zero `http://` or `https://` requests occur during load and interaction.
  - `tests/test_dev_script.py`: Add unit tests for `ui-install`, `ui-dev`, `ui-build`, `ui-lint`, `ui-test`, `ui-check`, missing-`npm` / missing-`node_modules` errors, `HULLGUARD_SKIP_UI_BUILD=1`, and SHA-256 hash skip/rebuild behavior (including file deletion).
  - `tests/test_hatch_build.py`: Unit-test `CustomBuildHook` skipping `version == "editable"`, running on `sdist`/`wheel`, reusing existing `config_ui.html` from unpacked `sdist`, `HULLGUARD_SKIP_UI_BUILD=1`, missing-`node_modules` fail-fast error, and cross-platform `npm` resolution.

#### 9. `codecov.yml`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, and `.github/pull_request_template.md` (Modify)

- **Type / Scope:** CI/CD pipelines, coverage flags, and PR checklist (`codecov.yml` exists on `origin/main` after PR #49 merged; pull `main` before editing).
- **Proposed Changes:**
  - `codecov.yml`: Add path-scoped `flags:` block preserving existing `require_ci_to_pass: true` and `informational: true`:

    ```yaml
    flags:
      python:
        paths:
          - src/hullguard/
        carryforward: true
      ui:
        paths:
          - ui/src/lib/
        carryforward: true
    ```

  - `.github/workflows/ci.yml`:
    - Add `ui-build-and-test` (`ubuntu-latest`, Node 22, npm cache keyed on `ui/package-lock.json`) running `npm --prefix ui ci`, Biome `lint` & `format:check`, `tsc --noEmit`, `npm --prefix ui run test:coverage`, `npm --prefix ui run build`, Codecov upload (`token: ${{ secrets.CODECOV_TOKEN }}`, `files: ui/coverage/lcov.info`, `flags: ui`, `disable_search: true`, `fail_ci_if_error: false`), and `actions/upload-artifact` uploading `src/hullguard/assets/config_ui.html` as `config-ui-html`.
    - Update `test-and-build` (all 9 OS/Python matrix jobs) to add `needs: ui-build-and-test`, download `config-ui-html` into `src/hullguard/assets/config_ui.html` before `scripts/dev.py test` and `uv build --wheel`, set `HULLGUARD_SKIP_UI_BUILD: "1"`, and tag Python's `coverage.xml` Codecov upload with `flags: python`.
    - Update `ui-browser-tests` to add `needs: ui-build-and-test`, download `config-ui-html` into `src/hullguard/assets/config_ui.html` before `pytest tests/test_config_ui_browser.py`, and set `HULLGUARD_SKIP_UI_BUILD: "1"`.
    - Update `lint-and-typecheck` mypy invocation to `mypy src scripts hatch_build.py`.
  - `.github/workflows/release.yml`: Add `actions/setup-node` (Node 22, cache `ui/package-lock.json`) and `npm --prefix ui ci` before `scripts/dev.py test`, then pass `HULLGUARD_SKIP_UI_BUILD: "1"` to `uv build --wheel` so it reuses the fresh HTML built by `scripts/dev.py test`.
  - `.github/pull_request_template.md`: Update the UI hygiene checklist item to reference `ui/` instead of hand-editing `src/hullguard/assets/config_ui.html`.

#### 10. Documentation & Workspace Skill (`docs/designs/visual/DESIGN.md` (Move from `docs/designs/DESIGN.md` & Modify), `docs/designs/custom-config-ui.md`, `docs/designs/initial-spec.md`, `README.md`, `CONTRIBUTING.md`, `RELEASE.md`, `CHANGELOG.md`, `.agents/skills/hullguard-config-ui/SKILL.md`) (Modify)

- **Type / Scope:** Visual spec deduplication, link hygiene for `scripts/dev.py check-docs`, and contributor/release runbooks.
- **Proposed Changes:**
  - Move `docs/designs/DESIGN.md` to `docs/designs/visual/DESIGN.md`, delete duplicated OKLCH/hex/pixel token tables (pointing to `../../../ui/src/styles/globals.css`), retain visual philosophy, OrcaSlicer WebView invariants, and Stitch prompts, and update internal links: `../images/hullguard-icon.svg`, `../images/hullguard-icon-320.png`, `../images/hullguard-icon-512.png` -> `../../images/...`; `[globals.css](globals.css)` -> `../../../ui/src/styles/globals.css`; `[config_ui.html](../../src/hullguard/assets/config_ui.html)` -> inline code referencing `../../../ui/`.
  - Update inbound Markdown links pointing to `DESIGN.md` (`README.md`, `CONTRIBUTING.md`, etc.) to `docs/designs/visual/DESIGN.md`.
  - Replace relative file links pointing to the gitignored `src/hullguard/assets/config_ui.html` in `CONTRIBUTING.md`, `CHANGELOG.md`, and `docs/designs/initial-spec.md` with inline code references or links to `ui/` so `scripts/dev.py check-docs` passes on fresh clones before building.
  - Add a top cross-link header note in `docs/designs/custom-config-ui.md` stating that this document supersedes its build-tooling non-goal, zero-build-tooling wheel packaging steps, and naive `"http://"` substring test rule.
  - Update `README.md`, `CONTRIBUTING.md`, `RELEASE.md`, and `.agents/skills/hullguard-config-ui/SKILL.md` for Node.js `>=22` and `scripts/dev.py ui-install` / `ui-dev` / `ui-build` / `ui-check`; in `CONTRIBUTING.md` and `RELEASE.md`, update `mypy src scripts` to `mypy src scripts hatch_build.py`, add `ui-build-and-test` to CI job lists, document `release.yml`'s Node 22 + `npm --prefix ui ci` step, and note running `scripts/dev.py ui-build` before standalone `pytest`.

### Verification Plan

- **UI Lint, Format, Typecheck & Build:** Run `.venv/bin/python scripts/dev.py ui-check` — must exit `0` with zero Biome, `tsc`, Vitest, or build errors.
- **UI Coverage Report:** Run `npm --prefix ui run test:coverage` — must emit `ui/coverage/lcov.info` covering `src/lib/**/*.ts` with exit code `0`.
- **Codecov Configuration & Flag Validation:** Run `curl -fsS --data-binary @codecov.yml https://codecov.io/validate` expecting `Valid!`, and verify on the PR that Codecov reports coverage for both `python` and `ui` flags without config or upload errors.
- **Python Unit, Contract & Offline Hygiene Tests:** Run `.venv/bin/python scripts/dev.py test` — confirms `ensure_ui_built()`, all `tests/` pass (including `test_config_ui.py` `HTMLParser` URL checks, `< 512 KB` budget, `test_dev_script.py`, `test_hatch_build.py`), and the CLI idempotency smoke test (running the post-processor twice on sample G-code to verify stable output) passes.
- **Playwright Chromium Behavioral E2E:** Run `.venv/bin/python -m pytest -v tests/test_config_ui_browser.py` — confirms all 5 switches, bidirectional `solid_flow_mult` slider/text sync, Radix `Select` popup visibility and theme styling, Radix `Collapsible` auto-expand, legacy migration, Restore/Undo, Preset Override, read-only locking, brand SVG fills, uniform green `default: <value>` badges, `scripts/preview_config_ui.py` output, and zero outbound `http://`/`https://` network requests.
- **Wheel/Editable Build & Isolated Offline Verification:** Confirm `uv sync --group dev` succeeds without Node.js; then remove `src/hullguard/assets/config_ui.html` and run `.venv/bin/python scripts/dev.py build --verify` — confirms `hatch_build.py` regenerates `config_ui.html`, Hatchling bundles the gitignored file via `artifacts`, and `verify-wheel` runs `hullguard.render_config_ui()` inside an isolated offline venv without `orca` or Node.js on `PATH`.
- **Static Analysis & Link Checks:** Run `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, `.venv/bin/mypy src scripts hatch_build.py`, and `.venv/bin/python scripts/dev.py check-docs` (also verified with `src/hullguard/assets/config_ui.html` deleted) — all must exit `0`.
- **Manual Desktop Host Check (Pre-Merge / Pre-Release):** Install the built `.whl` into OrcaSlicer `2.5.0-dev+` on macOS/Windows/Linux and verify live light/dark `--orca-*` theme switching, Radix `Select` dropdown positioning inside the Plugins and Preset dialogs, and saving/reopening configs.

---

*Drafted with EGM*
