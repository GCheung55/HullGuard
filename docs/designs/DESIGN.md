---
name: HullGuard Config UI
colors:
  background: '#ffffff'
  on-background: '#0c0a09'
  surface: '#ffffff'
  surface-bright: '#ffffff'
  surface-dim: '#e7e5e4'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#fafaf9'
  surface-container: '#f5f5f4'
  surface-container-high: '#f4f4f5'
  surface-container-highest: '#e7e5e4'
  surface-variant: '#f5f5f4'
  on-surface: '#0c0a09'
  on-surface-variant: '#79716b'
  inverse-surface: '#0c0a09'
  inverse-on-surface: '#fafaf9'
  outline: '#a6a09b'
  outline-variant: '#e7e5e4'
  surface-tint: '#00786f'
  primary: '#00786f'
  on-primary: '#f0fdfa'
  primary-container: '#009689'
  on-primary-container: '#f0fdfa'
  inverse-primary: '#00bba7'
  secondary: '#f4f4f5'
  on-secondary: '#18181b'
  secondary-container: '#f5f5f4'
  on-secondary-container: '#1c1917'
  tertiary: '#e17100'
  on-tertiary: '#ffffff'
  tertiary-container: '#ffd230'
  on-tertiary-container: '#1c1917'
  error: '#e7000b'
  on-error: '#ffffff'
  error-container: '#fde6e7'
  on-error-container: '#e7000b'
typography:
  page-title:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.015em
  section-heading:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '600'
    lineHeight: 20px
    letterSpacing: -0.005em
  group-label:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '600'
    lineHeight: 16px
    letterSpacing: 0.06em
  field-label:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '600'
    lineHeight: 18px
    letterSpacing: '0'
  body-description:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 18px
    letterSpacing: '0'
  mono-value:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 18px
    letterSpacing: '0'
  badge-label:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '600'
    lineHeight: 14px
    letterSpacing: 0.02em
rounded:
  none: 0px
  sm: 0.2rem
  DEFAULT: 0.45rem
  md: 0.325rem
  lg: 0.45rem
  xl: 0.7rem
  full: 9999px
spacing:
  unit: 4px
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  xl: 32px
  gutter: 12px
  margin-dialog: 20px
  max-width: 680px
---

# Design System: HullGuard Configuration UI

## 1. Visual Theme & Atmosphere

HullGuard's custom configuration dialog embodies a **precision-machined, utilitarian CAD aesthetic** tailored for OrcaSlicer's desktop WebView host. Grounded in crisp architectural surfaces with calibrated **subtly rounded shadcn/ui geometry** (`--radius: 0.45rem` / `~7px` on cards, containers, and badges, stepping down to `0.325rem` / `~5px` on inputs, buttons, alerts, and inline code tags, paired with pill-shaped switches), the interface eliminates decorative fluff so extrusion engineers can adjust flow-attenuation parameters between test prints with zero visual ambiguity. Every boundary relies on crisp 1px hairline stone strokes rather than heavy drop shadows, preserving visual clarity even inside compact dialog panes on macOS WKWebView, Windows WebView2, and Linux WebKitGTK.

The tonal balance pairs high-contrast warm stone neutrals (**Pure Canvas White** `#ffffff` and **Obsidian Stone** `#0c0a09` in light mode; inverting to `#0c0a09` and **Chalk Stone** `#fafaf9` in dark mode) with a focused **Calibrated Deep Teal** (`#00786f`) primary action accent and a stepped **Amber-to-Copper Caution Ramp** (`#ffd230` to `#973c00`) reserved strictly for expert slicer feature-type safeguards and migration warnings. Everyday tuning stays uncluttered in a calm three-control primary card (`enabled`, `solid_flow_mult`, `propagate_layers`), while the remaining 10 calibration knobs sit behind a collapsed **Advanced** drawer accented with real-time count and error pills.

---

## 2. Color Palette & Roles

All colors below are converted directly from the OKLCH custom properties declared in [`globals.css`](../../ui/src/styles/globals.css) (a reference-only token sheet not imported at runtime). Because HullGuard runs offline inside OrcaSlicer's WebView, [`config_ui.html`](../../src/hullguard/assets/config_ui.html) inlines static `--hg-*` hex/`rgba` equivalents and lets `--orca-*` host variables override matching base/accent surfaces when injected by OrcaSlicer while retaining these exact shadcn tokens as fallbacks and status colors.

### Primary Foundation

| Descriptive Name | Hex | Source Token (`:root` Light) | Functional Role |
|:---|:---|:---|:---|
| **Pure Canvas White** | `#ffffff` | `--background` (`oklch(1 0 0)`), `--card`, `--popover` | Primary WebView canvas, elevated section cards, input interiors |
| **Warm Alabaster** | `#fafaf9` | `--sidebar` (`oklch(0.985 0.001 106.423)`) | Sticky header/footer bands, grouped Advanced panel subheaders |
| **Warm Quarry Tint** | `#f5f5f4` | `--muted`, `--accent`, `--sidebar-accent` (`oklch(0.97 0.001 106.424)`) | Collapsed accordion headers, hover washes, disabled-state callouts, range slider tracks |
| **Cool Zinc Fog** | `#f4f4f5` | `--secondary` (`oklch(0.967 0.001 286.375)`) | Secondary action button fills (**Restore Defaults**, **Reset Preset Override**) |
| **Chiseled Stone Hairline** | `#e7e5e4` | `--border`, `--input`, `--sidebar-border` (`oklch(0.923 0.003 48.717)`) | 1px flat container borders, divider rules, default form control outlines |

### Accent & Interactive

| Descriptive Name | Hex | Source Token (`:root` Light) | Functional Role |
|:---|:---|:---|:---|
| **Calibrated Deep Teal** | `#00786f` | `--primary` (`oklch(0.511 0.096 186.391)`) | Primary **Save** button fill, active Switch track fill, slider fill/thumb |
| **Mint Frost Ink** | `#f0fdfa` | `--primary-foreground`, `--sidebar-primary-foreground` (`oklch(0.984 0.014 180.72)`) | High-contrast text inside Teal primary fills |
| **Vibrant Jade Accent** | `#009689` | `--sidebar-primary` (`oklch(0.6 0.118 184.704)`) | Hover state on Primary **Save** button, `"N customized"` active summary dot, slider hover handle |
| **Pewter Focus Wire** | `#a6a09b` | `--ring`, `--sidebar-ring` (`oklch(0.709 0.01 56.259)`) | Keyboard `:focus-visible` 2px outline on inputs, switches, accordions, and buttons |

### Typography & Text Hierarchy

| Descriptive Name | Hex | Source Token (`:root` Light) | Functional Role |
|:---|:---|:---|:---|
| **Obsidian Stone** | `#0c0a09` | `--foreground`, `--card-foreground`, `--popover-foreground`, `--sidebar-foreground` (`oklch(0.147 0.004 49.25)`) | Page title, setting labels, active numeric readouts, high-contrast prose |
| **Deep Charcoal** | `#1c1917` | `--accent-foreground`, `--sidebar-accent-foreground` (`oklch(0.216 0.006 56.043)`) | Accordion header labels, hover state text, table headers |
| **Slate Graphite** | `#18181b` | `--secondary-foreground` (`oklch(0.21 0.006 285.885)`) | Text inside Secondary buttons (**Restore Defaults** / **Reset Preset Override**) |
| **Weathered Umber** | `#79716b` | `--muted-foreground` (`oklch(0.553 0.013 58.071)`) | Plain-English parameter helper descriptions, units, defaults reference, standalone preview caption |

### Functional States & Caution Ramp

The `--chart-1` through `--chart-5` warm amber-to-copper scale from `globals.css` provides a cohesive warning ramp for the **Expert / Caution** subsection (`target_solid_types`, `excluded_surface_types`), legacy migration banners, and inactive-plugin notices without inventing off-palette hues:

| Descriptive Name | Hex | Source Token (`:root` / Derived) | Functional Role |
|:---|:---|:---|:---|
| **Signal Crimson** | `#e7000b` | `--destructive` (`oklch(0.577 0.245 27.325)`) | Invalid input borders, inline field validation errors, cross-field overlap alerts, `"N errors"` badge |
| **Rose Wash Surface** | `#fde6e7` | 10% `--destructive` over `--background` | Tinted background behind inline error summary and failed save banner |
| **Solar Amber Highlight** | `#ffd230` | `--chart-1` (`oklch(0.879 0.169 91.605)`) | Amber caution background wash (at 12% opacity) behind stripped-key / inactive notices |
| **Signal Amber** | `#fe9a00` | `--chart-2` (`oklch(0.769 0.188 70.08)`) | Left accent rule (`3px solid`) on migration banner and `"Standalone Preview Mode"` pill border |
| **Burnished Copper** | `#e17100` | `--chart-3` (`oklch(0.666 0.179 58.318)`) | Left accent border (`3px solid`) on **Expert / Caution** feature-type container (`target_solid_types`, `excluded_surface_types`) |
| **Rust Ochre Ink** | `#bb4d00` | `--chart-4` (`oklch(0.555 0.163 48.998)`) | Reference amber-ramp midtone in `globals.css`; live `config_ui.html` currently uses `#973c00` (`--hg-caution-ink`) for light-mode caution text and labels |
| **Deep Umber Sienna** | `#973c00` | `--chart-5` (`oklch(0.473 0.137 46.201)`) | High-contrast body copy inside light-mode amber caution notices |
| **Mint Leaf Wash** | `#f0fdf4` | Tailwind `bg-green-50` (with `#bbf7d0` `border-green-200` / `#166534` `text-green-800` ink) | Uniform `default: <value>` badge background across all 13 fields in light mode |

### Dark Mode Palette & OrcaSlicer Host Bridge Mapping

OrcaSlicer's WebView host injects `<style id="orca-host-theme-vars">` setting `--orca-bg`, `--orca-fg`, `--orca-muted`, `--orca-border`, `--orca-accent`, `--orca-accent-fg`, `--orca-font`, and toggles `html[data-orca-theme="dark"]` via `window.orca.onTheme(cb)`. Standalone browser previews fall back to `@media (prefers-color-scheme: dark)` only when `data-orca-theme` is unset. Zero `localStorage` is accessed.

| Token | `.dark` Hex (`globals.css`) | Source OKLCH | OrcaSlicer Bridge / Surface Mapping |
|:---|:---|:---|:---|
| `--background` | `#0c0a09` | `oklch(0.147 0.004 49.25)` | `var(--orca-bg, #0c0a09)` — Dialog canvas |
| `--foreground` | `#fafaf9` | `oklch(0.985 0.001 106.423)` | `var(--orca-fg, #fafaf9)` — Primary body & labels |
| `--card`, `--popover`, `--sidebar` | `#1c1917` | `oklch(0.216 0.006 56.043)` | Elevated settings cards, Advanced panel, footer |
| `--card-foreground`, `--popover-foreground`, `--accent-foreground`, `--sidebar-foreground`, `--sidebar-accent-foreground` | `#fafaf9` | `oklch(0.985 0.001 106.423)` | High-contrast text inside dark cards & headers |
| `--primary` | `#005f5a` | `oklch(0.437 0.078 188.216)` | Fallback primary CTA fill (superseded by `var(--orca-accent)` when inside OrcaSlicer) |
| `--primary-foreground` | `#f0fdfa` | `oklch(0.984 0.014 180.72)` | `var(--orca-accent-fg, #f0fdfa)` — Text on primary CTA |
| `--sidebar-primary` | `#00bba7` | `oklch(0.704 0.14 182.503)` | Bright Aqua Teal for active badges, slider thumbs, dark hover accents |
| `--sidebar-primary-foreground` | `#022f2e` | `oklch(0.277 0.046 192.524)` | Deep Abyssal Teal text on bright aqua badges |
| `--secondary` | `#27272a` | `oklch(0.274 0.006 286.033)` | Secondary action button fill in dark mode |
| `--secondary-foreground` | `#fafafa` | `oklch(0.985 0 0)` | Text inside dark secondary buttons |
| `--muted`, `--accent`, `--sidebar-accent` | `#292524` | `oklch(0.268 0.007 34.298)` | Dark accordion headers, hover highlights, slider tracks |
| `--muted-foreground` | `#a6a09b` | `oklch(0.709 0.01 56.259)` | `var(--orca-muted, #a6a09b)` — Helper copy & units |
| `--destructive` | `#ff6467` | `oklch(0.704 0.191 22.216)` | Luminous Coral Red errors & invalid borders on dark surfaces |
| `--border`, `--sidebar-border` | `rgba(255, 255, 255, 0.12)` | `oklch(1 0 0 / 12%)` | `var(--orca-border, rgba(255, 255, 255, 0.12))` — Crisp 1px card and divider borders |
| `--input` | `rgba(255, 255, 255, 0.16)` | `oklch(1 0 0 / 16%)` | Crisp input stroke (`--hg-input-border`) over dark surfaces |
| `--ring`, `--sidebar-ring` | `#79716b` | `oklch(0.553 0.013 58.071)` | Dark keyboard focus indicator |
| `--chart-1`..`--chart-5` | `#ffd230`, `#fe9a00`, `#e17100`, `#bb4d00`, `#973c00` | Unchanged OKLCH amber ramp | Use `#ffd230` (`--chart-1`) text / `#fe9a00` (`--chart-2`) border over `rgba(254, 154, 0, 0.12)` dark surface tint |
| `--hg-default-badge-*` | `#166534` (`dark:bg-green-800`) | `#15803d` (`dark:border-green-700`) / `#f0fdf4` (`dark:text-green-50`) | Uniform dark-mode surface, border, and ink for all `default: <value>` field badges |

### Brand Icon

- **Master Vector Source:** [`docs/images/hullguard-icon.svg`](../images/hullguard-icon.svg) (`viewBox="64 64 896 896"`, clean 6-path inlineable SVG with zero scripts or external URLs).
- **OrcaCloud Hub Thumbnail (`320×320`):** [`docs/images/hullguard-icon-320.png`](../images/hullguard-icon-320.png) (`320×320` transparent RGBA PNG, `< 2 MB`, matching OrcaCloud's exact stored icon size and displayed by OrcaSlicer's `PluginsDialog` via `thumbnail_url`).
- **High-Resolution Raster Export (`512×512`):** [`docs/images/hullguard-icon-512.png`](../images/hullguard-icon-512.png) (`512×512` transparent RGBA PNG, `< 2 MB`, for high-DPI surfaces).
- **Light Mode Mark Colors:** `#00887a` (upper shield + Benchy silhouette) and `#115a56` (lower layer wave bands).
- **Dark Mode Mark Colors:** `#00bba7` (upper shield + Benchy silhouette) and `#0d7a72` (lower layer wave bands).

---

## 3. Typography Rules

### Font Families (Zero Network Dependencies)

Because HullGuard's `config_ui.html` operates in an opaque-origin offline WebView with zero external URLs or CDN requests, typography inherits OrcaSlicer's `--orca-font` custom property first and falls back to native OS system stacks (with **Inter** and **JetBrains Mono** as the closest Stitch rendering equivalents for mockup previews):

- **UI Sans Stack:** `var(--orca-font, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif)` — clean neo-grotesque geometry for tight desktop forms.
- **Technical Monospace Stack:** `ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace` — strictly applied to numeric tuning inputs (`solid_flow_mult`, `propagate_layers`, thresholds), feature-type strings (`"Internal solid infill"`, `"Top surface"`), legacy JSON key badges, and `% flow relief` readouts using `font-variant-numeric: tabular-nums`.

### Hierarchy & Weights

| Role | Size / Line Height | Weight | Tracking | Color Role | Target Elements |
|:---|:---|:---|:---|:---|:---|
| **Page Title** | `18px / 24px` | `600` (SemiBold) | `-0.015em` | `--foreground` | `"HullGuard Configuration"` header |
| **Section Heading** | `14px / 20px` | `600` (SemiBold) | `-0.005em` | `--foreground` | **Primary Tuning** card header, **Advanced** summary label |
| **Group Subheader** | `11px / 16px` | `600` (SemiBold) | `+0.06em` uppercase | `--muted-foreground` | *Flow & Resync*, *Detection Thresholds*, *Diagnostics*, *Expert / Caution* |
| **Field Label** | `13px / 18px` | `600` (SemiBold) | `0` | `--foreground` | Setting titles (`solid_flow_mult`, `propagate_layers`, etc.) |
| **Body / Helper** | `12px / 18px` | `400` (Regular) | `0` | `--muted-foreground` | Plain-English print-effect explanations, defaults, banner body copy |
| **Mono Numeric / Feature List** | `13px / 18px` | `500` (Medium) | `0` | `--foreground` | Text/numeric inputs, `<textarea>` `;TYPE:` entries, inline code key pills |
| **Status / Count Badges** | `11px / 14px` | `600` (SemiBold) | `+0.02em` | Context-bound | `"N customized"`, `"N errors"`, `"Standalone Preview Mode"`, `"Read-Only Preset"` |

### Spacing Principles

- Vertical spacing between a **Field Label** and its input control is tightly locked at `4px`, followed by `6px` above the plain-English helper description, visually binding the control, explanation, and validation error into a single scannable unit.
- Numeric and live `% flow relief` values stay right-aligned or inline next to sliders with tabular lining figures so dragging `solid_flow_mult` from `0.90` to `0.85` never causes horizontal layout jitter.

---

## 4. Component Stylings

Every visual primitive follows the CSS `--radius: 0.45rem` (`7.2px`) token hierarchy (`0.45rem` for cards, accordions, and badges, `calc(var(--radius) - 2px)` = `0.325rem` / `~5px` for buttons, inputs, selects, textareas, banners, and inline code pills, and `rounded-full` for switches and slider thumbs), paired with flat elevation (`box-shadow: none`) and explicit 1px structural borders (`1px solid var(--border)`). Transitions are crisp `120ms ease` color/border shifts only—no bouncy springs or soft blurs.

### Buttons

- **Geometry:** Subtly rounded rectangle (`border-radius: calc(var(--radius) - 2px)` = `0.325rem`), minimum height `34px`, horizontal padding `14px`, vertical padding `6px`, `13px` SemiBold text.
- **Primary Button (`Save`):** Filled with `var(--orca-accent, var(--primary))` (`#00786f` light / `#005f5a` dark) and `var(--orca-accent-fg, var(--primary-foreground))` (`#f0fdfa`). Hover shifts to `--sidebar-primary` (`#009689` light / `#00bba7` dark with `#022f2e` ink). Disabled state (active when any validation error exists, `readOnly === true`, clean unchanged state if gated, or in-flight host save) reduces opacity to `0.45` with `cursor: not-allowed` and zero hover shift.
- **Secondary Button (`Restore Defaults` / `Reset Preset Override`):** Filled with `--secondary` (`#f4f4f5` light / `#27272a` dark), `1px solid var(--border)`, and `--secondary-foreground` ink. Hover shifts background to `--accent`. Label adapts automatically from `window.orca.getContext()`: **"Restore Defaults"** in the global Plugins dialog (in-memory reset) vs. **"Reset Preset Override"** in preset dialogs (disabled when `!hasPresetOverride`).
- **Inline Ghost Button (`Undo`):** Placed inline inside the `"Defaults loaded — click Save to apply"` confirmation banner. Transparent background, `1px solid var(--border)`, `26px` height, `--foreground` ink. Auto-dismisses immediately if the user edits any input afterward.

### Cards, Banners & Status Notices

- **Section Cards:** Subtly rounded containers (`border-radius: var(--radius)` = `0.45rem`) using `--card` (`#ffffff` light / `#1c1917` dark), `1px solid var(--border)` hairline border, zero drop shadow, `16px` internal padding (`20px` desktop comfortable spacing), and `12px` vertical gap between adjacent rows.
- **Top Banners (`aria-live="polite"`):** Full-width alert strips (`border-radius: 0.325rem`) above the Primary card with `12px 14px` padding, `1px solid var(--border)`, and a thick `3px solid` left accent bar:
  - **Inactive Plugin / Neutral Flow Notice** (`enabled === false` or `solid_flow_mult === 1.0`): Muted `--muted` background with `3px solid var(--ring)` border alerting the user that slicing will pass G-code through unchanged.
  - **Legacy / Stripped-Key Migration Banner**: Amber tint (`rgba(255, 210, 48, 0.12)`) with `3px solid var(--chart-2)` (`#fe9a00`), listing removed keys (e.g., `enable_speed_smoothing`, `enable_flow_attenuation`) and noting if `enable_flow_attenuation: false` was folded into `enabled: false`.
  - **Read-Only Preset Notice** (`context.readOnly === true`): `--muted` surface with lock notice; all inputs and action buttons rendered `disabled`.
  - **Save / Schema Error Banner**: `--error-container` wash (`#fde6e7` light / `rgba(255, 100, 103, 0.12)` dark) with `3px solid var(--destructive)`.
- **Mode Pill (`Standalone Preview Mode`):** Rendered in header right-slot only when `window.orca` is absent; `border-radius: 0.45rem` (`var(--radius)`), `--sidebar` background, `1px solid var(--chart-2)` outline, `11px` uppercase SemiBold label.

### Collapsible Advanced Accordion (`<details>`) & Badges

- **Container:** Native `<details>` / `<summary>` styled as a subtly rounded bordered card (`--card` body, `--muted` header bar at hover/collapsed state, `1px solid var(--border)`, `border-radius: 0.45rem`).
- **Header Badges (Right-Aligned):**
  - **`"N customized"` Pill:** Subtly rounded badge (`border-radius: 0.45rem`, `2px 8px` padding) shown when ≥1 of the 10 Advanced fields differs from default; styled with `1px solid var(--sidebar-primary)` and translucent teal background (`--hg-accent-tint`: `rgba(0, 150, 137, 0.10)` light / `rgba(0, 187, 167, 0.12)` dark).
  - **`"N errors"` Badge:** Subtly rounded destructive badge (`border-radius: 0.45rem`) filled with `--destructive` (`#e7000b` / `#ff6467`) and `#ffffff` text whenever any Advanced field fails live validation. Triggers automatic expansion (`details.open = true`) on initial load if a saved config contains an invalid or wrong-type Advanced value.
- **Internal Subgroups:** Divided cleanly inside the expanded body by `1px solid var(--border)` top rules and `11px` uppercase **Group Subheaders**: *Flow & Resync* (`attenuate_transition_bridges`, `preserve_top_backing_layer`, `enable_graduated_flow_decay`, `m82_resync_mode`), *Detection Thresholds* (`min_solid_e_mm`, `solid_jump_ratio`, `min_prev_sparse_e_mm`), *Diagnostics* (`emit_debug_comments`), and *Expert / Caution* (`target_solid_types`, `excluded_surface_types`).

### Inputs & Form Controls

- **Shared Input Surface:** `border-radius: 0.325rem` (`calc(var(--radius) - 2px)`), background `--card` (or `--background`), `1px solid var(--input)`, height `34px`, padding `6px 10px`, monospace font for numeric entries. Focus applies `outline: 2px solid var(--ring); outline-offset: 1px`. Invalid state replaces border with `1px solid var(--destructive)` and sets `aria-invalid="true"`, rendering a compact `12px` `--destructive` error line immediately beneath the control.
- **Boolean Toggles (`enabled`, *Flow & Resync* flags, `emit_debug_comments`):** All 5 boolean settings (Primary `enabled`, Advanced *Flow & Resync* booleans `attenuate_transition_bridges`, `preserve_top_backing_layer`, `enable_graduated_flow_decay`, and *Diagnostics* `emit_debug_comments`) use the standard right-aligned `shadcn/ui` `<Switch>` (`components/ui/switch.tsx`) with a pill-shaped `rounded-full` track (`36px × 20px` / `h-5 w-9`, `inline-flex items-center border-2 border-transparent`, `--input` when unchecked → `--primary` when checked) and a vertically centered `16px × 16px` (`h-4 w-4 rounded-full`) circular thumb (`#ffffff` `--background` in light mode; `#f0fdfa` `--primary-foreground` checked / `#fafaf9` `--foreground` unchecked in dark mode) translating smoothly (`translate-x-4` checked / `translate-x-0` unchecked).
- **Flow Multiplier Hybrid Control (`solid_flow_mult`):** Pairs a standard `shadcn/ui` `<Slider>` (`rounded-full` track with `--primary` fill and circular `#ffffff` / `--primary`-bordered thumb, `step="0.01"`, `min="0.75"`, `max="1.00"`) with a fixed-width (`88px`) `type="text" inputmode="decimal"` numeric box and a live muted badge showing `% relief` (e.g., `0.85` → `"-15% flow"`). Text entry avoids snapping valid 3-decimal values like `0.875` and rejects empty/non-finite strings.
- **Numeric Rows (`propagate_layers`, *Detection Thresholds*):** Both `propagate_layers` and the 3 *Detection Thresholds* (`min_solid_e_mm`, `solid_jump_ratio`, `min_prev_sparse_e_mm`) render as stacked two-column rows matching the same layout pattern: human-readable field name + inline monospace field key badge + plain-English description (including inclusive range hint) on the left, paired with a compact right-aligned monospace numeric input (`w-24`, `text-right`) on the right.
- **Enum Select (`m82_resync_mode`):** Subtly rounded `<select>` (`border-radius: 0.325rem`) aligned to the right of its label/key/description row, displaying human-readable options (`"Local G92 resync (default)"`, `"Propagate E offset"`).
- **Field Default Value Badges (`default: <value>`):** Rendered inline immediately beside each monospace field key badge inside `.hg-label-row` across all 13 fields using uniform colors across every field (`bg-green-50` / `#f0fdf4` fill, `#bbf7d0` border, `#166534` ink in light mode; `dark:bg-green-800` / `#166534` fill, `#15803d` border, `#f0fdf4` ink in dark mode), `--radius: 0.45rem` rounding, tabular monospace typography, and `.textContent`-only dynamic formatting from `field.default`.

### Domain-Specific Component: Expert / Caution Feature-Type Lists

- **Purpose:** Protects `target_solid_types` and `excluded_surface_types` at the bottom of **Advanced** without hiding configurability.
- **Visual Treatment:** Wrapped in a distinct nested box (`border-radius: 0.325rem`, `1px solid var(--border)` outer stroke with a `3px solid var(--chart-3)` Burnished Copper left border and subtle `rgba(255, 210, 48, 0.08)` top caution header band).
- **Caution Header:** Displays `"EXPERT / CAUTION"` micro-badge + clear warning notice (`--chart-5` light / `--chart-1` dark): *"Only modify these OrcaSlicer `;TYPE:` / `; FEATURE:` names if you inspect your G-code comments—mismatched or overlapping names can disable detection or attenuate visible top surfaces."*
- **List Editors:** Two vertical newline-delimited `<textarea>` controls (`rows="3"`, monospace `13px`, `border-radius: 0.325rem`, `resize: vertical`) that trim and filter empty lines live and highlight **both** textareas simultaneously in `--destructive` if case-insensitive intersection detects any shared entry (for example, `"Top surface"` appearing in both lists).

---

## 5. Layout Principles

### Grid & Structure

- **Single-Column Dialog Layout:** Centered single column capped at `max-width: 680px` (`margin: 0 auto`) with `20px` outer dialog padding on desktop, filling `100%` width cleanly inside narrower WebView containers (`>= 480px`).
- **Two-Column Internal Split (Inputs):** Within **Primary** and **Advanced** field rows at container widths `>= 520px`, text labels + descriptions occupy the left flexible column (`minmax(0, 1fr)`) while compact controls (toggles, numeric text inputs, selects) align cleanly to the right (`auto` / `140px–200px` max). Full-width controls (`solid_flow_mult` slider row, Expert `<textarea>` lists, banners) span the entire inner card width.
- **Sticky Action Footer:** Bottom bar pinned cleanly below the scrollable configuration cards with `--sidebar` background (`#fafaf9` light / `#1c1917` dark) and `1px solid var(--border)` top hairline, left-aligning the contextual reset button (**Restore Defaults** / **Reset Preset Override**) and right-aligning the save status text + primary **Save** button.

### Whitespace & Alignment

- **4px Baseline Rhythm:** All padding, vertical gaps, and control heights snap strictly to 4px multiples (`4px`, `8px`, `12px`, `16px`, `20px`, `24px`).
- **Collapsed-by-Default Discipline:** Initial render height remains compact (~380–440px) so everyday tuning (`enabled`, `solid_flow_mult`, `propagate_layers`) plus action buttons fit comfortably above the fold inside OrcaSlicer's Plugins modal without vertical scrolling.

### Responsive Behavior, Accessibility & Offline Integrity

- **Container Adaptation:** Below `520px`, two-column label/control rows stack vertically with `8px` gap and full-width controls, preserving ≥`34px`–`40px` click/tap height on all interactive targets.
- **Semantic Accessibility:** Every input binds an explicit `<label for>`, links its description and error node via `aria-describedby`, toggles `aria-invalid="true"` on failure, and announces banner updates via `aria-live="polite"`.
- **Safe DOM Updates:** Schema JSON escapes `<`, `>`, and `&` (`\u003c`, `\u003e`, `\u0026`), and all client-side values render via `.textContent` / `.value` (never `innerHTML`).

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
   > Render the same subtly rounded (`--radius: 0.45rem`) HullGuard Configuration dialog in Dark Mode over Obsidian Stone (`#0c0a09`) canvas and `#1c1917` cards with 1px subtle white borders. Show the Advanced section expanded with an opaque Luminous Coral Red (`#ff6467`) `"2 errors"` badge on the accordion summary bar. Display clean uppercase micro-headers for *Flow & Resync*, *Detection Thresholds* (stacked two-column rows matching `propagate_layers` with right-aligned inputs including `-1.0` outlined in `#ff6467`), and *Diagnostics* with right-aligned pill `<Switch>` controls. At the bottom, feature the **Expert / Caution** container framed with a 3px Burnished Copper (`#e17100`) left border and `#ffd230` caution header containing two monospace multi-line textareas (`target_solid_types` and `excluded_surface_types`) both highlighted in Coral Red (`#ff6467`) due to duplicate `"Top surface"` conflict, keeping the bottom "Save" button visibly disabled.

3. **Prompt 3 — Migration Banner & Preset Override Scope State:**
   > Render the HullGuard Configuration dialog in Light Mode displaying a subtly rounded (`0.325rem`) top amber migration notice (12% `#ffd230` tint, 3px `#fe9a00` left accent) stating `"Migrated legacy config: removed enable_speed_smoothing, folded enable_flow_attenuation: false -> enabled: false"` alongside an inactive-plugin notice bar. Show the sticky footer adapted for OrcaSlicer preset scope with a Secondary button labeled "Reset Preset Override" on the left and active Teal "Save" button on the right.

### Incremental Iteration

- Verify consistent `--radius: 0.45rem` scaling across cards (`0.45rem`), badges (`0.45rem`), interactive controls and inline code tags (`0.325rem`), and pill-shaped `<Switch>` / `<Slider>` tracks across browser platforms.
- Check dark-mode WCAG AA contrast on `--muted-foreground` (`#a6a09b` on `#1c1917`), `--destructive` (`#ff6467` on `#1c1917`), and caution amber (`#ffd230` on `rgba(254, 154, 0, 0.12)` over `#1c1917`) before finalizing CSS tints.
- Keep **Primary Tuning** uncluttered—never promote thresholds or diagnostic flags out of **Advanced** without updating the 1:1 `UI_FIELD_META` parity contract.
