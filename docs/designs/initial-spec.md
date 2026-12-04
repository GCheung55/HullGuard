Target File: docs/designs/initial-spec.md

# HullGuard — EGM-Ready Concepts Brief & Design Spec

## 1. Problem Statement & Non-Goals (Anti-Blindspot Check)

**HullGuard** mitigates the FDM "Benchy hull line"—a compound horizontal defect at abrupt sparse-to-solid transitions (e.g., decks, box floors) caused by (a) constrained internal solid-infill outward bulging and differential thermal contraction, and (b) outer-wall surface-sheen discontinuities from step-changes in extrusion velocity.

### Exact Scope Boundaries (v1.0)

- **Target Host & Runtime:** OrcaSlicer 2.5.0-dev+ embedded CPython (`>=3.12`) Plugin System (PR #14530).
- **Supported Plugin Type & Hook:** `orca.slicing.SlicingPipelineCapabilityBase` executing exclusively at `orca.slicing.Step.psGCodePostProcess` (in-place mutation of `ctx.gcode_path` on the slicing worker thread).
- **Core Mitigations Automated:**
- Sparse-to-solid transition layer detection via per-layer extrusion-delta (`ΔE`) analysis.
- Selective internal solid-infill flow attenuation on flagged transition layers (excluding visible top surfaces).
- Downward-only Z-axis outer-wall speed ramping across adjacent layers with strict modal feedrate (`F`) restoration.

- **Configuration & Packaging:** PEP 723 single-file or `.whl` package with per-preset JSON configuration overrides stored in `data_dir()/orca_plugins/config.json` (capability name must omit `;` for OrcaSlicer manifest compatibility).

### Explicit Non-Goals (Out of Scope for v1.0)

- **Live Slicing-Graph Geometry Mutation (`posPerimeters`, `posPrepareInfill`, `posInfill`):** Excluded; `SlicingPipelineContext.object` (`const PrintObject*`) and `orca.host` meshes are read-only, and Python mutability over `LayerRegion::fill_surfaces` is unverified without C++ `pybind11` or `libslic3r` changes.
- **Automated `.3mf` Modifier Injection (Height Range / Negative-Volume Moats):** Deferred to a separate pre-slice `ScriptPluginCapabilityBase` workflow; v1.0 does not perform `.3mf` round-trips or OS IPC re-imports.
- **Naive Layer-Time Smoothing:** Explicitly prohibited; OrcaSlicer #8107 proved slowing fast layers to match solid-deck layer times smears defects and degrades print quality.
- **G-Code Feature Reordering / Line-Type Print Ordering (#8137):** Deferred to an upstream OrcaSlicer project; reordering `;TYPE:` blocks post-slice breaks travel routing, retractions, wipes, and collision avoidance.
- **Thermal/Fan Lookahead (`M104`/`M106`) & Continuous Multi-Layer Perimeters:** Out of scope due to hotend thermal inertia and nozzle-collision risks.
- **Main-Thread UI Dialogs:** Forbidden inside `execute(ctx)` (runs on slicing worker thread).

---

## 2. Architectural Decisions & Trade-offs (Pre-Brainstorm Log)

| Decision Area            | Chosen Option                                                                                                      | Rejected Alternatives                                                   | Technical Rationale                                                                                                                                                |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Execution Seam**       | `orca.slicing.Step.psGCodePostProcess` (in-place G-code rewrite)                                                   | `posPrepareInfill` / `posInfill` live-graph hooks; C++ `libslic3r` fork | Only seam verified production-usable in 2.5.0-dev without C++ changes; zero fork maintenance; `ctx.gcode_path` is pre-allowed by `PluginAuditManager`.             |
| **Transition Detection** | Per-layer positive `ΔE` spike detection on `;TYPE:Internal solid infill` relative to neighbors `L(i-1)` / `L(i+1)` | Layer-time delta detection; 3D mesh normal scanning                     | `ΔE` directly measures deposited solid mass; avoids layer-time coupling failure (#5573, #8107) and requires no `numpy`/mesh parsing in v1.0.                       |
| **Speed Smoothing**      | Two-pass (forward + backward) downward-only Z-axis cap on median `;TYPE:Outer wall` feedrate                       | Bidirectional speed averaging; global layer-time throttling             | Downward-only capping never accelerates slow overhangs or small perimeters; proven effective for sheen bands (`smooth-z-wall-speed-plugin`, #16399).               |
| **Flow Attenuation**     | Scale positive XY `ΔE` by `solid_flow_mult` strictly on `;TYPE:Internal solid infill` in flagged layers            | Global flow reduction; attenuating `;TYPE:Top surface`                  | Automates Prusa Research's manual deck-flow relief without weakening normal layers or causing top-surface pilling.                                                 |
| **Motion Parsing**       | Parse `G1`, `G2`, and `G3` moves with modal `F` and `M82`/`M83`/`G92` state tracking                               | `G1`-only regex; stateless per-line `F`/`E` replacement                 | Arc Fitting emits `G2`/`G3` on curved hulls; omitting them corrupts absolute `E` accounting. Modal `F` bleed slows subsequent inner walls/travels unless restored. |
| **Idempotency**          | File-top sentinel comment `; HULLGUARD_APPLIED v<semver>`                                                          | Stateless re-runs; temp-file tracking                                   | Non-Bambu profiles invoke `psGCodePostProcess` separately on export and upload; sentinel prevents double flow-scaling and double speed-capping.                    |
| **Language & Packaging** | Pure Python `>=3.12` stdlib core (`hullguard/` package built as `.whl` + single-file entry wrapper)                | C++ extension; `numpy`/`shapely` dependencies                           | Zero third-party install friction via OrcaSlicer's bundled `uv`; testable headlessly via `pytest` without an OrcaSlicer binary.                                    |

|

---

## 3. System Contracts & Data Schemas

### 3.1 Host Plugin Interface Contract

- **Entrypoint:** `HullGuardCapability(orca.slicing.SlicingPipelineCapabilityBase)`
- **Capability Name:** `"HullGuard"` (no semicolons)
- **Input:** `ctx: orca.slicing.SlicingPipelineContext`
- Required attributes: `ctx.step`, `ctx.gcode_path: str`, `ctx.config_value(key: str)` (with fallback to plugin JSON config).
- Precondition: If `ctx.step != orca.slicing.Step.psGCodePostProcess`, return `orca.ExecutionResult.success()` immediately (no-op).

- **Output:** `orca.ExecutionResult`
- `success(msg)`: File atomically replaced in place (write to `<gcode_path>.tmp`, `os.replace` to `gcode_path`).
- `skipped(reason)`: File untouched (sentinel present, `enabled == False`, or `0` layer markers).
- `failure(orca.PluginResult.RecoverableError, msg)`: Original file preserved untouched; never leave partial writes.

### 3.2 Configuration Schema (`HullGuardConfig`)

```python
@dataclass(frozen=True)
class HullGuardConfig:
    enabled: bool = True
    # Transition detection
    min_solid_e_mm: float = 15.0          # [0.1, 10000.0] Min internal solid infill ΔE to qualify
    solid_jump_ratio: float = 2.5         # [1.1, 50.0]    Trigger if cur > max(neighbor, 0.1) * ratio
    propagate_next_layer: bool = True     # Flag L(i+1) if it also meets min_solid_e_mm
    # Flow attenuation
    enable_flow_attenuation: bool = True
    solid_flow_mult: float = 0.95         # [0.75, 1.00]   Multiplier for internal solid infill ΔE
    target_solid_types: tuple[str, ...] = ("Internal solid infill",)
    excluded_surface_types: tuple[str, ...] = ("Top surface", "Bottom surface")
    # Z-axis outer-wall speed ramping
    enable_speed_smoothing: bool = True
    max_z_speed_step_mm_s: float = 20.0   # [1.0, 500.0]   Max outer-wall speed delta per layer
    min_outer_wall_speed_mm_s: float = 10.0  # [1.0, 500.0] Floor for computed speed cap
    outer_wall_type: str = "Outer wall"
    # Diagnostics
    emit_debug_comments: bool = False     # Append per-layer HullGuard metadata comments

```

### 3.3 Internal Data Schemas

```python
class ExtrusionMode(Enum):
    ABSOLUTE = "M82"
    RELATIVE = "M83"

@dataclass
class LayerStats:
    index: int
    z_height: float | None                # Parsed from ;Z:<float> if present
    layer_height: float | None            # Parsed from ;HEIGHT:<float> if present
    solid_infill_e: float                 # Sum of positive XY ΔE in target_solid_types
    sparse_infill_e: float                # Sum of positive XY ΔE in "Sparse infill"
    outer_wall_median_f: float | None     # Median feedrate (mm/min) of positive XY outer-wall moves

@dataclass
class RewriteState:
    extrusion_mode: ExtrusionMode = ExtrusionMode.ABSOLUTE
    active_tool: int = 0                  # Tracks T<n> toolchanges
    current_type: str = ""                # Active ;TYPE:<name>
    in_e: float = 0.0                     # Cumulative input E (per active extruder)
    out_e: float = 0.0                    # Cumulative output E (per active extruder)
    intended_modal_f: float | None = None # Slicer's last commanded F (mm/min)
    emitted_modal_f: float | None = None  # Actual last F written to output G-code
    e_state_by_tool: dict[int, tuple[float, float]] = field(default_factory=dict) # tool -> (in_e, out_e)

```

### 3.4 G-Code Parsing & Mutation Rules (Deterministic State Machine)

**Pipeline State Transitions:**
`READ_FILE` $\rightarrow$ `CHECK_SENTINEL` $\rightarrow$ `SPLIT_LAYERS` $\rightarrow$ `PASS1_ANALYZE` $\rightarrow$ `DETECT_TRANSITIONS` $\rightarrow$ `SOLVE_Z_SPEED_CAPS` $\rightarrow$ `PASS2_REWRITE` $\rightarrow$ `ATOMIC_WRITE`

**Parsing & Mutation Invariants:**

1. **Comment Stripping:** Strip inline `;...` comments before parsing G-code tokens (`G`, `X`, `Y`, `I`, `J`, `R`, `E`, `F`, `T`), preserving original trailing comments on output lines.
2. **Layer Splitting:** Split on `^;LAYER_CHANGE\b`. Everything before the first `;LAYER_CHANGE` is `header`.
3. **Extrusion Mode & Resets:**

- `M82` $\rightarrow$ `ABSOLUTE`; `M83` $\rightarrow$ `RELATIVE`.
- `G92 E<val>` $\rightarrow$ set both `in_e = val` and `out_e = val` (do not assume `E0`).
- `T<n>` $\rightarrow$ save `(in_e, out_e)` for old tool, load `(in_e, out_e)` for tool `n` (default `(0.0, 0.0)`).

4. **Motion Detection (`G0`, `G1`, `G2`, `G3`):**

- Extruding XY move: command is `G1`, `G2`, or `G3`; contains `E` with $\Delta E > 0$; contains at least one of `X`, `Y`, `I`, `J`, `R`. (Pure retractions/deretractions with no XY/IJ/R are excluded from scaling and speed capping.)

5. **Flow Attenuation (Pass 2):**

- Input $\Delta E$: `e_val` if `RELATIVE`, else `e_val - in_e`. Update `in_e`.
- `scale = cfg.solid_flow_mult` iff `enable_flow_attenuation` AND `layer_idx in flagged_layers` AND `current_type in target_solid_types` AND `is_extruding_xy_move`; else `1.0`.
- `new_delta = delta_e * scale`.
- Output `E`: `new_delta` if `RELATIVE`, else `out_e + new_delta`. Update `out_e`.
- Rewrite `E` token with `:.5f` precision whenever `scale != 1.0` OR (`ABSOLUTE` and `abs(out_e - e_val) > 1e-6`).

6. **Downward-Only Speed Cap & Modal `F` Restoration (Pass 2):**

- Feedrate caps (in mm/min): initialize `caps[i] = stats[i].outer_wall_median_f`. Forward pass: `caps[i] = min(caps[i], caps[i-1] + max_step_f)`. Backward pass: `caps[i] = min(caps[i], caps[i+1] + max_step_f)`. Clamp non-None caps to `>= min_outer_wall_speed_mm_s * 60.0`.
- On any `G0`/`G1`/`G2`/`G3`: if explicit `F<val>` exists, update `intended_modal_f = val`.
- **Inside `outer_wall_type`:** if `is_extruding_xy_move`, `cap_f is not None`, and `intended_modal_f is not None` and `intended_modal_f > cap_f + 1.0`: target `F = cap_f`.
- **Exiting `outer_wall_type` (or non-capped move):** target `F = intended_modal_f`.
- **Emission Rule:** Emit/replace `F<target:.1f>` if `target != emitted_modal_f` (within `0.5` mm/min tolerance); update `emitted_modal_f = target`. This guarantees capped outer-wall speeds never bleed into subsequent inner walls, infill, or travel moves.

---

## 4. Failure Modes & Edge Cases (Goldfish Audit Targets)

| Scenario                                    | Trigger / Input Condition                                                                        | Exact Expected System Behavior                                                                                                                                                                                                                                                                                   |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Double Execution (Idempotency)**          | Non-Bambu export followed by upload invokes `psGCodePostProcess` twice                           | Line 1 matches `^; HULLGUARD_APPLIED\b`; return `ExecutionResult.skipped(...)` immediately with zero file modification.                                                                                                                                                                                          |
| **Missing Layer Markers**                   | G-code lacks `;LAYER_CHANGE` (e.g., non-OrcaSlicer or custom start-only file)                    | `len(layer_blocks) == 0`; return `ExecutionResult.skipped("No ;LAYER_CHANGE markers found")`; file untouched.                                                                                                                                                                                                    |
| **Malformed G-Code / Unparseable Float**    | Corrupted numeric token (e.g., `G1 X10 Eabc`) or binary file                                     | Catch `(ValueError, UnicodeDecodeError)` before write; abort atomic replacement; return `RecoverableError`; original file intact.                                                                                                                                                                                |
| **Arc Fitting (`G2`/`G3`)**                 | Curved outer walls or solid infill emitted as `G2`/`G3` with `I`/`J`/`R` and `E`                 | Parser treats `G2`/`G3` identically to `G1` for `ΔE` accounting, flow scaling, and outer-wall speed capping; `I`/`J`/`R` tokens preserved verbatim.                                                                                                                                                              |
| **Modal Feedrate Bleed**                    | `;TYPE:Outer wall` capped to `F2400`, followed by `;TYPE:Inner wall` `G1 X... E...` omitting `F` | `RewriteState` detects `emitted_modal_f (2400) != intended_modal_f (e.g., 6000)` and injects `F6000.0` on the first move after exiting outer wall.                                                                                                                                                               |
| **Multi-Extruder / AMS Toolchanges**        | `T0` $\rightarrow$ `T1` switches with separate `G92 E0` or independent absolute `E` counters     | `e_state_by_tool` isolates `(in_e, out_e)` per tool index; prime tower `;TYPE:Prime tower` is excluded from solid-infill detection and flow scaling.                                                                                                                                                             |
| **Non-Zero `G92 E` Reset**                  | `G92 E12.5` instead of `G92 E0`                                                                  | Reset both `in_e` and `out_e` to `12.5` (parsed float) to prevent cumulative `E` drift in `M82` mode.                                                                                                                                                                                                            |
| **Variable Layer Heights**                  | `;HEIGHT:` varies across Z (e.g., `0.08` mm to `0.28` mm)                                        | Transition detector evaluates `ΔE` (already proportional to extruded plastic volume regardless of layer height); speed smoothing scales `max_step_f` proportionally if `layer_height` is present (optional normalized step or strict per-layer step per config—v1.0 uses strict per-layer step for determinism). |
| **Non-Benchy Overhangs / Small Perimeters** | Slicer drops outer-wall `F` on overhang layers (e.g., `F1200`) adjacent to `F6000` normal walls  | Downward-only two-pass solver never raises `F1200`; steps down neighboring `F6000` layers smoothly toward `F1200` to eliminate gloss bands without harming overhang cooling.                                                                                                                                     |
| **Visible Top Surface Exclusion**           | Flagged transition layer contains both `;TYPE:Internal solid infill` and `;TYPE:Top surface`     | Only `;TYPE:Internal solid infill` receives `solid_flow_mult`; `;TYPE:Top surface` remains at `scale = 1.0` to prevent surface pilling/under-extrusion.                                                                                                                                                          |
| **Absolute `E` Drift After Scaling**        | `M82` file where layer 40 scales `ΔE` by `0.95` and layer 41 has `scale = 1.0`                   | Every subsequent `M82` extrusion until the next `G92 E` is shifted by the accumulated offset (`out_e - in_e`) so unflagged layers extrude exact original `ΔE`.                                                                                                                                                   |
| **Preview / Time Estimate Desync**          | Non-Bambu printer profile runs hook at export rather than slice time                             | Expected OrcaSlicer host behavior (#10814, #17139); plugin does not attempt UI refresh and logs completion via `ExecutionResult.success()`.                                                                                                                                                                      |

|

---

## 5. Atomic Implementation Slices

Execute in strict sequential order. Each slice must pass its deterministic verification command before advancing.

| Slice                                         | Goal & Scope                                                                                                                               | Target Repo File Paths          | Deterministic Verification Command |
| --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------- | ---------------------------------- |
| **Slice 1: Core Schemas & Config Validation** | Define `HullGuardConfig`, `LayerStats`, `RewriteState`, `ExtrusionMode`, and bounds validation (rejecting out-of-range multipliers/steps). | `src/hullguard/__init__.py`<br> |

<br>`src/hullguard/models.py`<br>

<br>`src/hullguard/config.py`<br>

<br>`tests/test_config.py` | `pytest -q tests/test_config.py` |
| **Slice 2: G-Code Lexer, Layer Splitter & Pass-1 Analyzer** | Implement comment-safe `G0`/`G1`/`G2`/`G3`/`M82`/`M83`/`G92`/`T<n>` parser, `;LAYER_CHANGE` splitter, and `analyze_layers()` returning `list[LayerStats]`. | `src/hullguard/parser.py`<br>

<br>`src/hullguard/analyzer.py`<br>

<br>`tests/fixtures/benchy_snippet.gcode`<br>

<br>`tests/test_analyzer.py` | `pytest -q tests/test_analyzer.py` |
| **Slice 3: Transition Detector & Z-Speed Solver** | Implement `detect_transition_layers()` (jump ratio + min E + next-layer propagation) and `compute_smoothed_outer_feeds()` (two-pass downward-only cap + floor clamp). | `src/hullguard/solver.py`<br>

<br>`tests/test_solver.py` | `pytest -q tests/test_solver.py` |
| **Slice 4: Pass-2 Rewriter (Flow, Speed, Modal `F`, `M82`/`M83`)** | Implement `rewrite_gcode()` with exact `M82`/`M83`/`G92`/`T<n>` tracking, `G2`/`G3` arc handling, selective solid-infill scaling, modal `F` restoration, and sentinel injection. | `src/hullguard/rewriter.py`<br>

<br>`tests/test_rewriter.py` | `pytest -q tests/test_rewriter.py` |
| **Slice 5: End-to-End Pipeline, Atomic I/O & Standalone CLI** | Wire `process_gcode_file(path, cfg)` with temp-file atomic replace, sentinel idempotency check, and a headless CLI for G-code diff auditing. | `src/hullguard/pipeline.py`<br>

<br>`src/hullguard/cli.py`<br>

<br>`tests/test_pipeline_e2e.py` | `pytest -q tests/test_pipeline_e2e.py && python -m hullguard.cli --in tests/fixtures/benchy_snippet.gcode --out /tmp/hg_out.gcode --verify-idempotent` |
| **Slice 6: OrcaSlicer Plugin Adapter & Packaging** | Implement `HullGuardCapability(orca.slicing.SlicingPipelineCapabilityBase)` and `HullGuardPlugin(orca.base)` with mockable `orca` bridge tests and PEP 723 / `pyproject.toml` wheel metadata. | `src/hullguard/orca_plugin.py`<br>

<br>`plugin/hullguard_entry.py`<br>

<br>`pyproject.toml`<br>

<br>`tests/test_orca_plugin.py` | `pytest -q tests/ && python -m build --wheel --no-isolation` |
