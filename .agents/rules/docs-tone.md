---
description: User-facing documentation and public copy guidelines for HullGuard.
---

# HullGuard User-Facing Documentation Guidelines

- Write public descriptions (`README.md`, `docs/orca-cloud.md`, release notes) in plain, approachable 3D-printing language; avoid low-level G-code/firmware jargon (e.g., raw G-code tokens, streaming pass internals) in general overview sections unless writing a technical reference or troubleshooting note.
- Set realistic user expectations for print-quality results: state clearly that HullGuard reduces the Benchy hull line, and that completely removing it may require additional tuning across printer, filament, slicer, and plugin settings (not just plugin config—e.g., `solid_flow_mult`, wall count, line width, flow/pressure advance calibration, or pairing with wall-speed smoothing).
- Keep before/after print comparison headers clean and uncluttered (e.g., `Control (without HullGuard)` vs. `With HullGuard`); place test parameters and print setup details in a concise caption underneath rather than inside table headers.
