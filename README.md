<h1>
  <img src="docs/images/hullguard-icon.svg" alt="HullGuard" width="38" height="38" align="absmiddle" />
  HullGuard
</h1>

An OrcaSlicer (`2.5.0-dev+`) G-code post-processing plugin and standalone CLI that reduces the Benchy hull line by attenuating internal solid-infill flow on sparse-to-solid transition layers.

[![CI](https://github.com/GCheung55/HullGuard/actions/workflows/ci.yml/badge.svg)](https://github.com/GCheung55/HullGuard/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/GCheung55/HullGuard/graph/badge.svg)](https://codecov.io/gh/GCheung55/HullGuard)
[![Release](https://img.shields.io/github/v/release/GCheung55/HullGuard?include_prereleases)](https://github.com/GCheung55/HullGuard/releases)
[![OrcaSlicer](https://img.shields.io/badge/OrcaSlicer-2.5.0--dev%2B-00786f.svg)](https://github.com/OrcaSlicer/OrcaSlicer)
[![Python](https://img.shields.io/badge/python-%3E%3D3.12-3776ab.svg)](pyproject.toml)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue.svg)](LICENSE)

---

## About

The Benchy hull line forms where sparse interior infill meets dense solid infill (such as a deck or flat floor). The abrupt jump in extrusion volume spikes nozzle pressure and pushes outer perimeters outward, leaving a visible horizontal ridge around the print.

HullGuard reads sliced G-code in two streaming passes:

1. **Detect transitions:** It locates layers where solid infill spikes sharply above a preceding sparse infill layer (looking back across `Internal bridge` capping layers and multi-layer `infill_combination` intervals, while ignoring bottom shells).
2. **Attenuate internal flow safely:** It scales extrusion (`E`) on `Internal solid infill` (and optional `Internal bridge`) moves across flagged layers and `propagate_layers` above them, ramps flow linearly back toward `1.0`, shields visible top surfaces and their immediate backing layer, and resynchronizes absolute (`M82`) extruder coordinates cleanly.

> **Recommended Pairing:** Pair HullGuard with [**Smoothing Wall Speed Along Z**](https://github.com/persano/smooth-z-wall-speed-plugin) for best print results. HullGuard adjusts interior extrusion flow, while *Smoothing Wall Speed Along Z* smooths outer-wall speed transitions across Z layers. HullGuard never alters feedrate (`F`) tokens, so both plugins compose without conflict.

### Print Comparison (Before / After)

| Control (without HullGuard) | With HullGuard |
| :---: | :---: |
| ![Baseline 3DBenchy lower hull printed without HullGuard showing the horizontal hull line defect](docs/images/benchy-before.png) | ![3DBenchy lower hull printed with HullGuard only showing a reduced horizontal hull line](docs/images/benchy-after.png) |

*Printed on a Bambu Lab X1C using the `0.20mm Standard` profile (`0.4mm` nozzle). Only the bottom portion of the 3DBenchy was printed to save filament while still reproducing the horizontal hull line defect. The **With HullGuard** sample excludes [Smoothing Wall Speed Along Z](https://github.com/persano/smooth-z-wall-speed-plugin) to isolate HullGuard's effect; HullGuard visibly reduces the hull line, though additional tuning (or pairing with wall-speed smoothing) may be needed to minimize it further.*

---

## Features

- **Custom offline HTML Config UI:** Groups three everyday tuning controls up front, tucks ten calibration fields inside a collapsed **Advanced Settings** panel, validates inputs before you click **Save**, and follows OrcaSlicer's light and dark themes.
- **Streaming two-pass pipeline:** Processes multi-megabyte G-code files under 50 MB peak memory without loading the whole file into RAM.
- **Dialect and extrusion-mode safe:** Supports Klipper, Marlin, Bambu, and RepRap comment dialects, `G0`/`G1`/`G2`/`G3` moves, `G90`/`G91` XYZ modes, `M82` (`local_g92` or `offset_propagate`), `M83`, and UTF-8 BOM inputs.
- **Top-surface and backing protection:** Leaves visible `Top surface` and `Bottom surface` layers at full flow, protects the solid backing layer directly beneath a top surface (`preserve_top_backing_layer`), and ramps flow smoothly back to `1.0` (`enable_graduated_flow_decay`).
- **Atomic, idempotent writes:** Stamps `; HULLGUARD_APPLIED` in the header so re-running the plugin on export and upload skips already-processed files without double-scaling extrusion.
- **Automatic legacy config migration:** Migrates removed keys from `v0.0.1`–`v0.0.3` configs at slice time, in CLI `--config` mode, and inside the Config UI (folding `"enable_flow_attenuation": false` into `"enabled": false`).
- **Read-only diagnostic inspector:** `--inspect` reports sparse/solid extrusion, flagged and protected layers, estimated `E` delta, and relevant `.3mf` settings without modifying files.
- **Zero runtime dependencies & typed packaging:** Ships as a pure-Python `>=3.12` wheel (`.whl`) with a PEP 561 [`py.typed`](src/hullguard/py.typed) marker, verified in CI across Python `3.12`, `3.13`, and `3.14` with Ruff and mypy.

---

## Requirements & Installation

### Requirements

- **OrcaSlicer `2.5.0-dev+`** (for plugin mode)
- **Python `>= 3.12`** (for the standalone CLI or building from source)
- **Node.js `>= 22`** (only when building the Config UI or wheel from source; not required for installing prebuilt wheels or running the standalone CLI)

### OrcaSlicer Plugin

#### Option 1: OrcaCloud Plugin Hub (Recommended)

1. Open OrcaSlicer's **Plugins → Plugin Hub** (or browse [OrcaCloud](https://cloud.orcaslicer.com)) and subscribe to **HullGuard**.
2. Refresh your subscribed plugins in OrcaSlicer's **Plugins** manager to install **HullGuard**.
3. Enable HullGuard in your print profile under **Prepare → Process (Advanced) → Others → Slicing Pipeline Plugin → HullGuard - Post Processor**.

#### Option 2: Manual `.whl` Install

1. Download `hullguard-<version>-py3-none-any.whl` from the [Releases](https://github.com/GCheung55/HullGuard/releases) page, or build it locally with `python scripts/dev.py ui-install` followed by `python scripts/dev.py build` (see [CONTRIBUTING.md](CONTRIBUTING.md)).
2. Open OrcaSlicer's **Plugins** manager and install the `.whl` file.
3. Enable HullGuard in your print profile under **Prepare → Process (Advanced) → Others → Slicing Pipeline Plugin → HullGuard - Post Processor**.

### Standalone CLI

Install from a built wheel into a Python `>= 3.12` environment:

```bash
pip install dist/hullguard-0.0.5-py3-none-any.whl
```

---

## Using HullGuard in OrcaSlicer

### 1. Enable HullGuard on a Print Profile

1. In OrcaSlicer's **Prepare** tab, turn **Advanced** mode on.
2. Open **Process → Others → Slicing Pipeline Plugin**.
3. Select **HullGuard - Post Processor** alongside [**Smoothing Wall Speed Along Z**](https://github.com/persano/smooth-z-wall-speed-plugin).

### 2. Edit Global or Per-Preset Settings

HullGuard serves a built-in graphical configuration dialog in two places:

- **Global defaults (Plugins Dialog):** Open **Plugins**, select **HullGuard**, and open its **Config** tab. **Restore Defaults** resets form fields in memory with a one-click **Undo** banner until you click **Save**.
- **Per-preset overrides (Process → Others):** Under **Plugin Configuration → Capabilities**, click **`Configure...`** to override settings for the active print preset. Click **Reset Preset Override** to drop the preset override and inherit global defaults again.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/config-ui-preset-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/config-ui-preset-light.png">
  <img alt="HullGuard Custom Configuration UI showing Primary Tuning controls and collapsed Advanced Settings in preset override mode" src="docs/images/config-ui-preset-light.png" width="680">
</picture>

<details>
<summary>View all 13 settings — Expanded Advanced view (Light &amp; Dark)</summary>
<br>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/config-ui-full-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/config-ui-full-light.png">
  <img alt="HullGuard Configuration UI with Advanced Settings expanded showing Flow &amp; Resync, Detection Thresholds, Diagnostics, and Expert feature-type lists" src="docs/images/config-ui-full-light.png" width="680">
</picture>
</details>

<details>
<summary>View live validation errors and Expert / Caution safeguards</summary>
<br>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/config-ui-validation-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/config-ui-validation-light.png">
  <img alt="HullGuard Configuration UI displaying inline validation errors, overlap protection, and disabled Save button" src="docs/images/config-ui-validation-light.png" width="680">
</picture>
</details>

### 3. Recommended Starting Configuration & Tuning

For standard 3DBenchy and functional PLA prints (paired with [**Smoothing Wall Speed Along Z**](https://github.com/persano/smooth-z-wall-speed-plugin)):

```json
{
  "enabled": true,
  "solid_flow_mult": 0.85,
  "propagate_layers": 1,
  "emit_debug_comments": false
}
```

Use this checklist when dialing in a filament or model:

- **Hull bulge still visible:** Lower `solid_flow_mult` to `0.82–0.85` or raise `propagate_layers` to `2`.
- **Gaps on visible deck/top surfaces:** Keep `preserve_top_backing_layer` enabled (`true` by default) so the solid layer immediately supporting `Top surface` prints at full flow.
- **Verify which layers changed:** Set `emit_debug_comments` to `true` to write `; HULLGUARD_DEBUG` comments into the G-code header of each layer, or inspect the sliced file with `hullguard --inspect`.
- **Upgrading from older versions:** Configs containing deprecated keys (`enable_flow_attenuation`, `enable_speed_smoothing`, etc.) migrate automatically via `migrate_config()`. Opening the Config UI and clicking **Save** rewrites the config in the clean 13-key format.

---

## Configuration Reference

### Primary Tuning Settings

| Key | Default | Range | Effect |
| :--- | :--- | :--- | :--- |
| `enabled` | `true` | `bool` | Master switch to activate or bypass HullGuard during slicing. |
| `solid_flow_mult` | `0.90` | `0.75–1.00` | Multiplies internal solid-infill flow on transition layers (`0.85` reduces bulge more aggressively). |
| `propagate_layers` | `2` | `0–10` | Extra solid layers above each primary transition layer to attenuate. |

### Advanced Settings

| Group | Key | Default | Purpose |
| :--- | :--- | :--- | :--- |
| Flow & Resync | `attenuate_transition_bridges` | `true` | Attenuates `Internal bridge` layers that cap sparse infill directly. |
| Flow & Resync | `preserve_top_backing_layer` | `true` | Keeps full flow on the solid backing layer beneath a visible top surface. |
| Flow & Resync | `enable_graduated_flow_decay` | `true` | Ramps flow linearly back toward `1.00` across `propagate_layers`. |
| Flow & Resync | `m82_resync_mode` | `"local_g92"` | Resynchronizes `M82` absolute `E` via local `G92` resets (`"local_g92"`) or continuous offset propagation (`"offset_propagate"`). |
| Detection | `min_solid_e_mm` | `15.0` | Minimum solid-infill extrusion (mm) required to qualify as a transition layer (`0.1–10000.0`). |
| Detection | `solid_jump_ratio` | `2.5` | Minimum ratio of current solid `E` to previous-layer solid `E` (`1.1–50.0`). |
| Detection | `min_prev_sparse_e_mm` | `0.5` | Minimum sparse infill `E` (mm) on the lookback layer confirming a sparse-to-solid jump (`0.0–10000.0`). |
| Diagnostics | `emit_debug_comments` | `false` | Writes `; HULLGUARD_DEBUG` per-layer transition and multiplier markers into output G-code. |
| Expert | `target_solid_types` | `["Internal solid infill"]` | OrcaSlicer `;TYPE:` / `; FEATURE:` names to attenuate (non-empty). |
| Expert | `excluded_surface_types` | `["Top surface", "Bottom surface"]` | OrcaSlicer `;TYPE:` / `; FEATURE:` names never attenuated (must stay disjoint from `target_solid_types`). |

---

## Standalone CLI Examples

All CLI invocations work identically via `hullguard`, `python -m hullguard`, or `python -m hullguard.cli`.

Check the installed CLI version (`-V` / `--version`):

```bash
hullguard --version
```

Write attenuated output to a new file and confirm idempotency:

```bash
hullguard --in benchy.gcode --out benchy_hg.gcode --verify-idempotent
```

Modify a G-code file in place with a JSON config file or `--solid-flow-mult` override (usable directly as an OrcaSlicer post-processing script):

```bash
python -m hullguard benchy.gcode --config hullguard.json --solid-flow-mult 0.85
```

Inspect a G-code file and its `.3mf` project archive without modifying either file:

```bash
python -m hullguard.cli --inspect --in benchy.gcode --3mf project.3mf --all-layers
```

---

## Troubleshooting & Limits

- **Binary `.bgcode` files:** HullGuard detects `.bgcode` headers and skips them cleanly (`ExecutionResult.skipped`) rather than raising an error. Switch to ASCII `.gcode` if you want post-processing applied.
- **Volumetric extrusion (`M200 D>0`):** Unsupported; HullGuard leaves volumetric G-code untouched and exits with a skip status.
- **Non-Bambu preview estimates:** Non-Bambu printer profiles run `psGCodePostProcess` on export after OrcaSlicer calculates preview times, so OrcaSlicer's preview UI does not reflect the post-processed filament total.
- **Custom `G92` firmware macros:** If your printer overrides `G92` in Klipper or Marlin and reacts poorly to injected `G92 E` resets in `M82` mode, switch `m82_resync_mode` to `"offset_propagate"` (or use relative `M83` extrusion).
- **Multi-object plates:** Sequential **By Object** prints reset Z per object and are partitioned automatically; **By Layer** plates are analyzed plate-wide.

---

## Documentation

- [Initial Design Specification](docs/designs/initial-spec.md)
- [Custom HTML Config UI Design Spec](docs/designs/custom-config-ui.md)
- [Config UI Build Architecture](docs/designs/config-ui-build-architecture.md)
- [Config UI Visual Design System (`DESIGN.md`)](docs/designs/visual/DESIGN.md)
- [OrcaCloud Listing Description](docs/orca-cloud.md)
- [Release Process](RELEASE.md)
- [Changelog](CHANGELOG.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, test and preview commands, and architecture rules (including keeping core modules free of `orca` imports).

## Security

Do not open public issues for security vulnerabilities. Follow the private reporting process in [SECURITY.md](SECURITY.md).

## License

HullGuard is licensed under the **GNU Affero General Public License v3.0 or later** (`AGPL-3.0-or-later`). See [LICENSE](LICENSE) for details.
