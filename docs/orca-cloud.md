**HullGuard** is an OrcaSlicer (`2.5.0-dev+`) plugin that helps reduce the **Benchy hull line**—the horizontal ridge that often appears on outer walls where a print transitions from sparse infill to a solid floor or deck.

## How It Works

When a print abruptly switches from sparse interior infill to a dense solid layer, extra filament pressure builds up in the nozzle and slightly pushes the outer walls outward.

After OrcaSlicer slices your model, HullGuard automatically finds those sparse-to-solid transition layers and gently dials back the **internal solid-infill flow** for a few layers before smoothly ramping back to normal. Visible top and bottom surfaces—and the support layer directly beneath a top surface—stay at full flow so surface quality is preserved.

**What to expect:** HullGuard visibly softens and reduces the hull line ridge, making transitions noticeably cleaner out of the box. Because the hull line is influenced by many factors, **it may not completely remove the line without additional tuning across your printer, filament, slicer, and plugin settings** (such as lowering the `solid_flow_mult` plugin setting, changing the number of walls or line width, calibrating filament flow/pressure advance, pairing with wall-speed smoothing, etc.).

> **Recommended Pairing:** For the cleanest results, pair HullGuard with [**Smoothing Wall Speed Along Z**](https://github.com/persano/smooth-z-wall-speed-plugin). HullGuard softens interior flow spikes while *Smoothing Wall Speed Along Z* smooths outer-wall speed changes, so the two plugins work together without conflict.

## Print Comparison (Before / After)

| Control (without HullGuard) | With HullGuard |
| :---: | :---: |
| ![Baseline 3DBenchy lower hull printed without HullGuard showing the horizontal hull line defect](images/benchy-before.png) | ![3DBenchy lower hull printed with HullGuard only showing a reduced horizontal hull line](images/benchy-after.png) |

*Printed on a Bambu Lab X1C using the `0.20mm Standard` profile (`0.4mm` nozzle). Only the bottom portion of the 3DBenchy was printed to save filament while still showing the horizontal hull line. The **With HullGuard** print excludes [Smoothing Wall Speed Along Z](https://github.com/persano/smooth-z-wall-speed-plugin) to show HullGuard's effect on its own; the ridge is noticeably reduced, though further tuning across printer, filament, slicer, and plugin settings (or pairing with wall-speed smoothing) can reduce it even further.*

## Key Features

- **Simple built-in Config UI:** Puts the three everyday controls (`enabled`, `solid_flow_mult`, `propagate_layers`) up front, tucks extra calibration options into a collapsed **Advanced Settings** section, checks your inputs before saving, and matches OrcaSlicer's light and dark themes.
- **Protects visible surfaces:** Keeps top and bottom surfaces—and the backing layer right under a top surface—at full flow to avoid gaps or thin decks.
- **Smooth flow recovery:** Gradually ramps interior flow back to 100% over the layers above the transition instead of jumping abruptly.
- **Broad printer compatibility:** Works with Bambu, Klipper, Marlin, and RepRap printers using standard ASCII G-code, with no external dependencies required.

![HullGuard Custom Configuration UI showing Primary Tuning controls and collapsed Advanced Settings](images/config-ui-preset-light.png)

## Quick Start in OrcaSlicer

1. Turn on **Advanced** mode in OrcaSlicer's **Prepare** tab.
2. Go to **Process → Others → Slicing Pipeline Plugin** and enable **HullGuard - Post Processor** (optionally alongside [Smoothing Wall Speed Along Z](https://github.com/persano/smooth-z-wall-speed-plugin)).
3. Adjust global defaults under **Plugins → HullGuard → Config**, or customize settings for a specific print preset under **Process → Others → Plugin Configuration → Capabilities → `Configure...`**.

### Everyday Settings

| Setting | Default | Range | Tuning Tip |
| :--- | :---: | :---: | :--- |
| `enabled` | `true` | On / Off | Turn HullGuard on or off for a print profile. |
| `solid_flow_mult` | `0.90` | `0.75–1.00` | Lower toward `0.82–0.85` (or down to `0.75`) if the hull line is still noticeable. |
| `propagate_layers` | `2` | `0–10` | Number of layers above the transition used to smoothly ramp flow back to 100%. |

## Notes

- Works with standard ASCII `.gcode` exports (binary `.bgcode` and volumetric extrusion files are safely skipped without errors).

## Links

- **Source & Documentation:** https://github.com/GCheung55/HullGuard
- **Releases & Changelog:** https://github.com/GCheung55/HullGuard/releases
- **Bug Reports & Feature Requests:** https://github.com/GCheung55/HullGuard/issues
