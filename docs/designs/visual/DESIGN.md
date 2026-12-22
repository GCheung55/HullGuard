# Design System: HullGuard Configuration UI

> **Single Source of Truth:** All live color, radius, font, and dark-mode CSS custom properties are defined and compiled directly from [`ui/src/styles/globals.css`](../../../ui/src/styles/globals.css). This document records visual design intent, OrcaSlicer WebView invariants, component behavior, and Stitch generation prompts without duplicating raw token tables.

## 1. Visual Theme & Atmosphere

HullGuard's custom configuration dialog embodies a **precision-machined, utilitarian CAD aesthetic** tailored for OrcaSlicer's desktop WebView host. Grounded in crisp architectural surfaces with calibrated **subtly rounded shadcn/ui geometry** (driven by `--radius` on cards, containers, and badges, stepping down to `--hg-radius-md` on inputs, buttons, alerts, and inline code tags, paired with pill-shaped switches), the interface eliminates decorative fluff so extrusion engineers can adjust flow-attenuation parameters between test prints with zero visual ambiguity. Every boundary relies on crisp 1px hairline stone strokes rather than heavy drop shadows, preserving visual clarity even inside compact dialog panes on macOS WKWebView, Windows WebView2, and Linux WebKitGTK.

The tonal balance pairs high-contrast warm stone neutrals (**Pure Canvas White** / **Obsidian Stone** in light mode, inverting in dark mode) with a focused **Calibrated Deep Teal** primary action accent and a stepped **Amber-to-Copper Caution Ramp** reserved strictly for expert slicer feature-type safeguards and migration warnings. Everyday tuning stays uncluttered in a calm three-control primary card (`enabled`, `solid_flow_mult`, `propagate_layers`), while the remaining 10 calibration knobs sit behind a collapsed **Advanced Settings** drawer accented with real-time count and error pills.

---

## 2. Color Palette & Roles

All live light, dark, and media-query fallback tokens live in [`ui/src/styles/globals.css`](../../../ui/src/styles/globals.css), which Vite compiles directly into the self-contained offline asset `src/hullguard/assets/config_ui.html` (source under [`ui/`](../../../ui/)). No manual OKLCH-to-hex conversion or duplicate token table is maintained here.

### Semantic Color Roles

- **Warm Stone Surfaces & Hairlines (`--background`, `--card`, `--popover`, `--muted`, `--secondary`, `--hg-surface-low`, `--hg-surface-container`, `--border`, `--input`):** Pure canvas white and warm stone tints in light mode (inverting to obsidian and dark ash surfaces in dark mode) with flat 1px hairline borders separating cards, grouped headers, and form controls.
- **Calibrated Deep Teal Primary Accent (`--primary`, `--primary-foreground`, `--hg-accent-hover`, `--hg-accent-tint`, `--hg-accent-ink`):** Used for the primary **Save** button, active switch tracks, slider fills/thumbs, and `"N customized"` pills. Superseded by `--orca-accent` / `--orca-accent-fg` when OrcaSlicer injects host theme variables.
- **Text & Focus Hierarchy (`--foreground`, `--card-foreground`, `--secondary-foreground`, `--accent-foreground`, `--muted-foreground`, `--ring`):** Obsidian/chalk high-contrast ink for titles, field labels, and numeric readouts; weathered umber/muted stone for plain-English helper descriptions and units; pewter focus wire for keyboard `:focus-visible` outlines.
- **Destructive Validation (`--destructive`, `--hg-error`, `--hg-on-error`, `--hg-error-bg`):** Signal crimson (light) / luminous coral red (dark) for invalid input borders, inline error messages, cross-field overlap alerts, and `"N errors"` badges.
- **Expert / Caution Amber Ramp (`--hg-caution-bg`, `--hg-caution-accent`, `--hg-caution-copper`, `--hg-caution-badge-bg`, `--hg-caution-badge-fg`, `--hg-caution-ink`):** Reserved strictly for legacy migration notices, standalone preview pills, and the **Expert / Caution** feature-type container. Light-mode `--hg-caution-ink` is standardized on `#973c00` for high-contrast body text.
- **Uniform Default-Value Badges (`--hg-default-badge-bg`, `--hg-default-badge-border`, `--hg-default-badge-fg`):** Soft green tint in light mode and deep forest green in dark mode applied uniformly to every `default: <value>` field badge.
- **Controls & Brand Tokens (`--hg-switch-off-bg`, `--hg-switch-thumb`, `--hg-slider-track`, `--hg-slider-border`, `--hg-brand-upper`, `--hg-brand-lower`):** Explicit high-contrast colors for switch tracks/thumbs, slider tracks/borders, and the inline SVG brand mark.

### OrcaSlicer Host Bridge & Theme Switching

OrcaSlicer's WebView host injects `<style id="orca-host-theme-vars">` setting `--orca-bg`, `--orca-fg`, `--orca-muted`, `--orca-border`, `--orca-accent`, `--orca-accent-fg`, and `--orca-font`, and toggles `html[data-orca-theme="dark"]` (or `"light"`) via `window.orca.onTheme(cb)`. Standalone browser previews fall back to `@media (prefers-color-scheme: dark)` only when `data-orca-theme` is unset (`html:not([data-orca-theme])`). Zero `localStorage` is accessed.

### Brand Icon

- **Master Vector Source:** [`docs/images/hullguard-icon.svg`](../../images/hullguard-icon.svg) (`viewBox="64 64 896 896"`, clean 6-path inlineable SVG with zero scripts or external URLs).
- **OrcaCloud Hub Thumbnail (`320×320`):** [`docs/images/hullguard-icon-320.png`](../../images/hullguard-icon-320.png) (`320×320` transparent RGBA PNG, `< 2 MB`, matching OrcaCloud's exact stored icon size and displayed by OrcaSlicer's `PluginsDialog` via `thumbnail_url`).
- **High-Resolution Raster Export (`512×512`):** [`docs/images/hullguard-icon-512.png`](../../images/hullguard-icon-512.png) (`512×512` transparent RGBA PNG, `< 2 MB`, for high-DPI surfaces).
- **Color Binding:** Brand mark fills bind to `--hg-brand-upper` and `--hg-brand-lower` in [`ui/src/styles/globals.css`](../../../ui/src/styles/globals.css).

---

## 3. Typography Rules

### Font Families (Zero Network Dependencies)

Because the compiled `src/hullguard/assets/config_ui.html` (built from [`ui/`](../../../ui/)) operates in an opaque-origin offline WebView with zero external URLs or CDN requests, typography inherits OrcaSlicer's `--orca-font` custom property first and falls back to native OS system stacks (with **Inter** and **JetBrains Mono** as the closest Stitch rendering equivalents for mockup previews):

- **UI Sans Stack (`--font-sans`):** `var(--orca-font, ...)` followed by native OS neo-grotesque system fonts for crisp desktop forms.
- **Technical Monospace Stack (`--hg-mono`):** System monospace stack applied strictly to numeric tuning inputs (`solid_flow_mult`, `propagate_layers`, thresholds), feature-type strings (`"Internal solid infill"`, `"Top surface"`), legacy JSON key badges, and `% flow relief` readouts using `font-variant-numeric: tabular-nums`.

### Hierarchy & Spacing Principles

- **Semantic Hierarchy:** Page title (`"HullGuard Configuration"`), section headings (**Primary Tuning**, **Advanced Settings**), uppercase group subheaders (*Flow & Resync*, *Detection Thresholds*, *Diagnostics*, *Expert / Caution*), field labels, plain-English helper copy, monospace numeric/feature values, and compact status/count badges maintain clear size and weight separation in component classes.
- **Bound Control Units:** Vertical spacing between a **Field Label**, its input control, and its plain-English helper description stays tight so each control, explanation, and inline validation error reads as a single scannable unit.
- **Tabular Alignment:** Numeric and live `% flow relief` values stay right-aligned or inline next to sliders with tabular lining figures so dragging `solid_flow_mult` from `0.90` to `0.85` never causes horizontal layout jitter.

---

## 4. Component Stylings

All components are built from stock shadcn/ui primitives (Radix-backed, `2B-lite` footprint under [`ui/`](../../../ui/)) sharing the radius hierarchy in [`ui/src/styles/globals.css`](../../../ui/src/styles/globals.css): `--radius` for cards, accordions, and badges; `--hg-radius-md` for buttons, inputs, selects, textareas, banners, and inline code pills; and `--hg-radius-pill` for switches and slider thumbs. Elevation stays flat (`box-shadow: none`) with explicit 1px `--border` hairlines and crisp color/border transitions—no bouncy springs or soft blurs.

### Buttons

- **Geometry & Variants:** Compact, subtly rounded controls (`--hg-radius-md`) with clear hover contrast.
- **Primary Button (`Save`):** Filled with `--primary` (`var(--orca-accent)` when injected by OrcaSlicer) and `--primary-foreground`, shifting to `--hg-accent-hover` on hover. Disabled state (any validation error, `readOnly === true`, clean unchanged state if gated, or in-flight host save) dims opacity with `cursor: not-allowed` and zero hover shift.
- **Secondary Button (`Restore Defaults` / `Reset Preset Override`):** Filled with `--secondary`, `1px solid var(--border)`, and `--secondary-foreground` ink; hover shifts to `--accent`. Label adapts automatically from `window.orca.getContext()`: **"Restore Defaults"** in the global Plugins dialog (in-memory reset) vs. **"Reset Preset Override"** in preset dialogs (disabled when `!hasPresetOverride`).
- **Inline Ghost Button (`Undo`):** Placed inline inside the `"Defaults loaded — click Save to apply"` confirmation banner. Transparent background with hairline `--border`; auto-dismisses immediately if the user edits any input afterward.

### Cards, Banners & Status Notices

- **Section Cards:** Rounded containers (`--radius`) using `--card`, `1px solid var(--border)`, zero drop shadow, comfortable inner padding, and consistent vertical gap between adjacent rows.
- **Top Banners (`aria-live="polite"`):** Full-width alert strips (`--hg-radius-md`) above the Primary card with `1px solid var(--border)` and a `3px solid` left accent bar:
  - **Inactive Plugin / Neutral Flow Notice** (`enabled === false` or `solid_flow_mult === 1.0`): `--muted` background with `3px solid var(--ring)` border alerting the user that slicing will pass G-code through unchanged.
  - **Legacy / Stripped-Key Migration Banner:** `--hg-caution-bg` tint with `3px solid var(--hg-caution-accent)`, listing removed keys (e.g., `enable_speed_smoothing`, `enable_flow_attenuation`) and noting if `enable_flow_attenuation: false` was folded into `enabled: false`.
  - **Read-Only Preset Notice** (`context.readOnly === true`): `--muted` surface with lock notice; all inputs and action buttons rendered `disabled`.
  - **Save / Schema Error Banner:** `--hg-error-bg` wash with `3px solid var(--destructive)`.
- **Mode Pill (`Standalone Preview Mode`):** Rendered in the header right-slot only when `window.orca` is absent; `--radius` rounding, `--hg-surface-low` background, `1px solid var(--hg-caution-accent)` outline, uppercase SemiBold label.

### Collapsible Advanced Settings Accordion & Badges

- **Container:** Built with Radix `Collapsible` (shadcn/ui `collapsible.tsx`), styled as a subtly rounded bordered card (`--card` body, `--muted` header bar on hover/collapsed state, `1px solid var(--border)`, `--radius` rounding), labeled **Advanced Settings**.
- **Header Badges (Right-Aligned):**
  - **`"N customized"` Pill:** Shown when ≥1 of the 10 Advanced fields differs from default; styled with `--hg-accent-ink` border/text and `--hg-accent-tint` translucent teal fill.
  - **`"N errors"` Badge:** Filled with `--destructive` / `--hg-error` and `--hg-on-error` text whenever any Advanced field fails live validation. Triggers automatic expansion on initial load if a saved config contains an invalid or wrong-type Advanced value.
- **Internal Subgroups:** Divided inside the expanded body by `1px solid var(--border)` top rules and uppercase **Group Subheaders**: *Flow & Resync* (`attenuate_transition_bridges`, `preserve_top_backing_layer`, `enable_graduated_flow_decay`, `m82_resync_mode`), *Detection Thresholds* (`min_solid_e_mm`, `solid_jump_ratio`, `min_prev_sparse_e_mm`), *Diagnostics* (`emit_debug_comments`), and *Expert / Caution* (`target_solid_types`, `excluded_surface_types`).

### Inputs & Form Controls

- **Shared Input Surface:** `--hg-radius-md` rounding, `--card` / `--background` surface, `1px solid var(--input)`, monospace font for numeric entries. Focus applies a visible `2px` `--ring` outline. Invalid state replaces the border with `--destructive`, sets `aria-invalid="true"`, and renders a compact `--destructive` error line immediately beneath the control.
- **Boolean Toggles (`enabled`, *Flow & Resync* flags, `emit_debug_comments`):** All 5 boolean settings use the right-aligned shadcn/ui `<Switch>` (`switch.tsx`) with a pill-shaped track (`--hg-switch-off-bg` unchecked → `--primary` checked) and a circular `--hg-switch-thumb` thumb transitioning smoothly between unchecked and checked positions. Use explicit CSS `transform: translateX(...)` rather than standalone `translate` so WebView animations and computed-transform checks remain consistent.
- **Flow Multiplier Hybrid Control (`solid_flow_mult`):** Pairs a shadcn/ui `<Slider>` (`--hg-slider-track` / `--hg-slider-border` / `--primary` fill, `step="0.01"`, `min="0.75"`, `max="1.00"`) with a fixed-width `type="text" inputmode="decimal"` numeric box and a live muted badge showing `% relief` (e.g., `0.85` → `"-15% flow"`). Text entry avoids snapping valid 3-decimal values like `0.875` and rejects empty/non-finite strings.
- **Numeric Rows (`propagate_layers`, *Detection Thresholds*):** Stacked two-column rows with human-readable label, monospace field key badge, `default: <value>` badge, and plain-English description (including inclusive range hint) on the left, paired with a compact right-aligned monospace numeric input on the right.
- **Enum Select (`m82_resync_mode`):** Built with Radix `Select` (shadcn/ui `select.tsx`), aligned to the right of its label/key/description row, displaying human-readable options (`"Local G92 resync (default)"`, `"Propagate E offset"`). Styled with `--popover` / `--popover-foreground` / `--border` so the dropdown menu matches light and dark WebView themes reliably.
- **Field Default Value Badges (`default: <value>`):** Rendered inline beside each monospace field key badge across all 13 fields using uniform `--hg-default-badge-*` tokens, `--radius` rounding, tabular monospace typography, and text-only rendering from `field.default`.

### Domain-Specific Component: Expert / Caution Feature-Type Lists

- **Purpose:** Protects `target_solid_types` and `excluded_surface_types` at the bottom of **Advanced Settings** without hiding configurability.
- **Visual Treatment:** Wrapped in a distinct nested box (`--hg-radius-md`, `1px solid var(--border)` outer stroke with a `3px solid var(--hg-caution-copper)` left border and subtle `--hg-caution-bg` top caution header band).
- **Caution Header:** Displays `"EXPERT / CAUTION"` micro-badge (`--hg-caution-badge-bg` / `--hg-caution-badge-fg`) + clear warning notice (`--hg-caution-ink`): *"Only modify these OrcaSlicer `;TYPE:` / `; FEATURE:` names if you inspect your G-code comments—mismatched or overlapping names can disable detection or attenuate visible top surfaces."*
- **List Editors:** Two vertical newline-delimited `<textarea>` controls (`rows="3"`, monospace, `--hg-radius-md`, `resize: vertical`) that trim and filter empty lines live and highlight **both** textareas simultaneously in `--destructive` if case-insensitive intersection detects any shared entry (for example, `"Top surface"` appearing in both lists).

---

## 5. Layout Principles

### Grid & Structure

- **Single-Column Dialog Layout:** Centered single column capped at `max-width: 680px` (`margin: 0 auto`) with `20px` outer dialog padding on desktop, filling `100%` width cleanly inside narrower WebView containers (`>= 480px`).
- **Two-Column Internal Split (Inputs):** Within **Primary** and **Advanced Settings** field rows at container widths `>= 520px`, text labels + descriptions occupy the left flexible column (`minmax(0, 1fr)`) while compact controls (toggles, numeric text inputs, selects) align cleanly to the right (`auto` / `140px–200px` max). Full-width controls (`solid_flow_mult` slider row, Expert `<textarea>` lists, banners) span the entire inner card width.
- **Sticky Action Footer:** Bottom bar pinned cleanly below the scrollable configuration cards with `--hg-surface-low` background and `1px solid var(--border)` top hairline, left-aligning the contextual reset button (**Restore Defaults** / **Reset Preset Override**) and right-aligning the save status text + primary **Save** button.

### Whitespace & Alignment

- **4px Baseline Rhythm:** All padding, vertical gaps, and control heights snap strictly to 4px multiples (`4px`, `8px`, `12px`, `16px`, `20px`, `24px`).
- **Collapsed-by-Default Discipline:** Initial render height remains compact (~380–440px) so everyday tuning (`enabled`, `solid_flow_mult`, `propagate_layers`) plus action buttons fit comfortably above the fold inside OrcaSlicer's Plugins modal without vertical scrolling.

### Responsive Behavior, Accessibility & Offline Integrity

- **Container Adaptation:** Below `520px`, two-column label/control rows stack vertically with `8px` gap and full-width controls, preserving ≥`34px`–`40px` click/tap height on all interactive targets.
- **Semantic Accessibility:** Every input binds an explicit `<label for>`, links its description and error node via `aria-describedby`, toggles `aria-invalid="true"` on failure, and announces banner updates via `aria-live="polite"`.
- **Safe DOM Updates & Offline Contract:** Schema JSON escapes `<`, `>`, and `&` (`\u003c`, `\u003e`, `\u0026`), client-side rendering never uses `innerHTML` / `dangerouslySetInnerHTML`, Biome `noRestrictedGlobals` bans `localStorage`/`sessionStorage`/`fetch`/`XMLHttpRequest`, and `HTMLParser` + Playwright tests verify zero outbound URLs or network requests in the compiled `src/hullguard/assets/config_ui.html`.

---

## 6. Design System Notes for Stitch Generation

### Language to Use

When generating mockups or screens with Stitch, describe the aesthetic as: **crisp utilitarian CAD tool UI**, **calibrated shadcn/ui subtle rounding (`--radius: 0.45rem` / `~7px` on cards and badges, `~5px` on buttons, inputs, alerts, and inline code tags, with pill-shaped switches and sliders)**, **flat paper-like elevation with 1px stone hairline borders**, **high-contrast technical typography with tabular monospace numbers**, **calm primary/advanced progressive disclosure**, and **warm amber engineering caution zones**. Avoid blurred glassmorphism, heavy drop shadows, or overly bubbly corners.

### Color References

- **Light Canvas & Card Surfaces:** Pure Canvas White (`#ffffff`), Warm Alabaster (`#fafaf9`), Warm Quarry Tint (`#f5f5f4`), Chiseled Stone Hairline (`#e7e5e4`)
- **Dark Canvas & Card Surfaces:** Obsidian Stone (`#0c0a09`), Dark Ash Card (`#1c1917`), Warm Charcoal Mute (`#292524`), Subtle White Hairline (`rgba(255, 255, 255, 0.12)`)
- **Primary Brand & Interactive Teal:** Calibrated Deep Teal (`#00786f` light / `#005f5a` dark), Mint Frost Ink (`#f0fdfa`), Vibrant Jade Hover (`#009689` light / `#00bba7` dark)
- **Validation & Expert Caution Ramp:** Signal Crimson (`#e7000b` light / `#ff6467` dark), Signal Amber (`#fe9a00`), Burnished Copper (`#e17100`), Deep Umber Sienna (`#973c00`)

### Component Prompts

1. **Prompt 1 — Light Mode Everyday Primary Tuning (Default Collapsed State):**
   > Create a clean desktop plugin configuration dialog in Pure Canvas White (`#ffffff`) and Warm Alabaster (`#fafaf9`) with subtly rounded shadcn/ui geometry (`0.45rem` cards and badges, `0.325rem` buttons, inputs, and inline code tags) and flat 1px Chiseled Stone (`#e7e5e4`) borders—no shadows. Header displays "HullGuard Configuration" in Obsidian Stone (`#0c0a09`) with a subtly rounded "Standalone Preview Mode" tag outlined in Signal Amber (`#fe9a00`). Below, a single Primary card contains 3 rows: a pill-shaped Calibrated Deep Teal (`#00786f`) `shadcn/ui` `<Switch>` for `enabled`, a synced `shadcn/ui` slider + monospace numeric box (`0.85`, inline `-15% flow` tag) for `solid_flow_mult`, and a right-aligned monospace integer field (`1`) for `propagate_layers`, each with concise plain-English Weathered Umber (`#79716b`) explanations. Beneath the Primary card sits a collapsed bordered accordion bar labeled "Advanced Settings (10)" with a Teal-outlined `"2 customized"` badge on the right. Sticky bottom footer shows "Restore Defaults" in Cool Zinc Fog (`#f4f4f5`) on the left and a Teal "Save" button on the right.

2. **Prompt 2 — Dark Mode Expanded Advanced + Live Validation Error + Expert Caution Zone:**
   > Render the same subtly rounded (`--radius: 0.45rem`) HullGuard Configuration dialog in Dark Mode over Obsidian Stone (`#0c0a09`) canvas and `#1c1917` cards with 1px subtle white borders. Show the **Advanced Settings** section expanded with an opaque Luminous Coral Red (`#ff6467`) `"2 errors"` badge on the accordion summary bar. Display clean uppercase micro-headers for *Flow & Resync*, *Detection Thresholds* (stacked two-column rows matching `propagate_layers` with right-aligned inputs including `-1.0` outlined in `#ff6467`), and *Diagnostics* with right-aligned pill `<Switch>` controls. At the bottom, feature the **Expert / Caution** container framed with a 3px Burnished Copper (`#e17100`) left border and `#ffd230` caution header containing two monospace multi-line textareas (`target_solid_types` and `excluded_surface_types`) both highlighted in Coral Red (`#ff6467`) due to duplicate `"Top surface"` conflict, keeping the bottom "Save" button visibly disabled.

3. **Prompt 3 — Migration Banner & Preset Override Scope State:**
   > Render the HullGuard Configuration dialog in Light Mode displaying a subtly rounded (`0.325rem`) top amber migration notice (12% `#ffd230` tint, 3px `#fe9a00` left accent) stating `"Migrated legacy config: removed enable_speed_smoothing, folded enable_flow_attenuation: false -> enabled: false"` alongside an inactive-plugin notice bar. Show the sticky footer adapted for OrcaSlicer preset scope with a Secondary button labeled "Reset Preset Override" on the left and active Teal "Save" button on the right.

### Incremental Iteration

- Verify consistent `--radius` scaling across cards, badges, interactive controls, inline code tags, and pill-shaped `<Switch>` / `<Slider>` tracks across browser platforms.
- Check dark-mode WCAG AA contrast on `--muted-foreground`, `--destructive`, and caution amber (`--hg-caution-ink` on `--hg-caution-bg` over `--card`) before finalizing CSS tints in [`ui/src/styles/globals.css`](../../../ui/src/styles/globals.css).
- Keep **Primary Tuning** uncluttered—never promote thresholds or diagnostic flags out of **Advanced Settings** without updating the 1:1 `UI_FIELD_META` parity contract.
