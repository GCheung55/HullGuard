# HullGuard — Design Specification (v1.0)

| Field | Value |
| --- | --- |
| **Status** | Revised Draft (Post-EGM Audit; DG1–DG5 Resolved) |
| **Target Release** | `v1.0.0` |
| **Target Host** | OrcaSlicer `2.5.0-dev+` ([SoftFever/OrcaSlicer#14530](https://github.com/SoftFever/OrcaSlicer/pull/14530), embedded CPython `>=3.12`) |
| **Distribution** | Pure-Python `.whl` package (`src/hullguard/`) + standalone CLI |
| **Document Path** | `docs/designs/initial-spec.md` |

---

## 1. Problem Statement, Scope & Non-Goals

**HullGuard** mitigates the FDM (Fused Deposition Modeling) "Benchy hull line"—a horizontal visual and dimensional defect at abrupt sparse-to-solid interior transitions (such as boat decks or box floors) caused by (a) constrained internal solid-infill outward bulging and differential thermal contraction, and (b) outer-wall surface-sheen discontinuities caused by step-changes in outer-wall print speed between adjacent layers.

### 1.1 Why Native Slicer Settings Are Insufficient

Native OrcaSlicer controls cannot automatically mitigate sparse-to-solid transitions without manual per-model intervention or print-wide side effects:

- Lowering global internal solid-infill flow ratio under-extrudes structural bottom shells and non-transition solid regions.
- Height-range modifiers require manual per-model Z-range authoring and break when a model is scaled or rotated.
- Uniform layer-time throttling smears cooling-time differences across adjacent layers ([SoftFever/OrcaSlicer#8107](https://github.com/SoftFever/OrcaSlicer/issues/8107)).

HullGuard automates transition detection and targeted flow relief directly in post-processed G-code, with optional layer-to-layer outer-wall XY speed smoothing.

### 1.2 Scope Boundaries (v1.0)

- **Target Host & Runtime:** OrcaSlicer `2.5.0-dev+` embedded CPython (`>=3.12`) Plugin System ([SoftFever/OrcaSlicer#14530](https://github.com/SoftFever/OrcaSlicer/pull/14530)), plus a standalone headless CLI (`python -m hullguard.cli`) usable independently or via standard slicer post-processing script hooks.
- **Supported Plugin Type & Hook:** `HullGuardPlugin(orca.base)` registering `HullGuardCapability(orca.slicing.SlicingPipelineCapabilityBase)`, executing exclusively at `orca.slicing.Step.psGCodePostProcess` via streaming atomic in-place replacement of `ctx.gcode_path` on the slicing worker thread.
- **Supported G-Code Dialects:** Both OrcaSlicer comment dialects—standard Klipper/Marlin/PrusaSlicer (`;LAYER_CHANGE`, `;Z:`, `;HEIGHT:`, `;TYPE:`) and Bambu Lab (`; CHANGE_LAYER`, `; Z_HEIGHT:`, `; LAYER_HEIGHT:`, `; FEATURE:`).
- **Core Mitigations Automated:**
  - Directional sparse-to-solid transition layer detection via decoupled solid-mass (`total_solid_e`) and sparse-infill (`sparse_infill_e`) per-layer analysis, tolerating intervening internal bridge layers and excluding solid bottom shells.
  - Selective internal solid-infill flow attenuation on flagged transition layers, excluding `excluded_surface_types` (`"Top surface"`, `"Bottom surface"`) and using local `G92` re-synchronization by default in `M82` mode.
  - Opt-in (`enable_speed_smoothing: bool = False` by default) downward-only layer-to-layer outer-wall XY speed ramping with modal feedrate (`F`) restoration, allowing users either to enable integrated smoothing or to compose cleanly with `smooth-z-wall-speed-plugin` ([SoftFever/OrcaSlicer#16399](https://github.com/SoftFever/OrcaSlicer/issues/16399)).
- **Configuration & Packaging:** Pure-Python `.whl` package (`pyproject.toml` with `src/hullguard/`) installed via OrcaSlicer's bundled [`uv`](https://docs.astral.sh/uv/) tool. Plugin configuration resolves through OrcaSlicer's `PythonPluginBase.get_config()` / `get_default_config()` mechanism (capability name `"HullGuard"` omits `;`, which OrcaSlicer uses as an internal manifest delimiter).

### 1.3 Non-Goals (v1.0)

- **Live Slicing-Graph Geometry Mutation (`posPerimeters`, `posPrepareInfill`, `posInfill`):** Excluded; `SlicingPipelineContext.object` (`const PrintObject*`) and `orca.host` meshes are read-only, and Python mutability over `LayerRegion::fill_surfaces` is unavailable without C++ `pybind11` or `libslic3r` modifications.
- **Automated `.3mf` Modifier Injection (Height Range / Negative-Volume Moats):** Deferred to a separate pre-slice `ScriptPluginCapabilityBase` workflow; v1.0 performs no `.3mf` round-trips or OS IPC re-imports.
- **Uniform Layer-Time Smoothing:** Excluded; slowing fast layers to match solid-deck layer times broadens defect bands across adjacent layers ([SoftFever/OrcaSlicer#8107](https://github.com/SoftFever/OrcaSlicer/issues/8107)).
- **G-Code Feature Reordering / Line-Type Print Ordering:** Excluded (tracked upstream in [SoftFever/OrcaSlicer#8137](https://github.com/SoftFever/OrcaSlicer/issues/8137)); reordering feature blocks post-slice invalidates travel routing, retractions, wipes, and collision avoidance.
- **Independent Multi-Extruder (IDEX) Per-Tool `E` Isolation Without `G92`:** Excluded in v1.0; single shared E-axis tracking (`M82`/`M83`/`G92`) covers single-extruder multi-material systems (Bambu AMS, Prusa MMU, ERCF) and standard toolchanges emitting `G92 E0`.
- **Multi-Object `By Layer` Per-Object Isolation:** Plate-wide layer aggregation is a known v1.0 limitation (while `By Object` sequential Z-resets are partitioned cleanly); per-object `By Layer` partitioning (`EXCLUDE_OBJECT_START` / `; printing object`) is deferred to v1.1.
- **Binary G-Code (`.bgcode`) & Volumetric Extrusion (`M200 D>0`):** Unsupported in v1.0; both are detected and cleanly skipped without error.
- **Thermal/Fan Lookahead (`M104`/`M106`) & Continuous Multi-Layer Perimeters:** Out of scope due to hotend thermal inertia and nozzle-collision risks.
- **Main-Thread UI Dialogs:** Forbidden inside `execute(ctx)` (runs on the slicing worker thread).

---

## 2. Architectural Decisions & Trade-offs

| Decision Area | Chosen Option | Rejected Alternatives | Technical Rationale |
| --- | --- | --- | --- |
| **Execution Seam (DG1)** | `orca.slicing.Step.psGCodePostProcess` plugin in v1.0 + standalone CLI (`hullguard.cli`) | `posPrepareInfill` / `posInfill` live-graph hooks; C++ `libslic3r` fork; CLI-only v1.0 | `psGCodePostProcess` is the only supported post-slice plugin hook in OrcaSlicer `2.5.0-dev` ([SoftFever/OrcaSlicer#14530](https://github.com/SoftFever/OrcaSlicer/pull/14530)) requiring no C++ changes. Keeping core processing decoupled in `src/hullguard/` lets the standalone CLI also work as a standard post-processing script on stable slicers. |
| **Speed Smoothing Default (DG2)** | Opt-in (`enable_speed_smoothing = False` default), downward-only ΔE-weighted two-pass solver | Always-on speed smoothing; bidirectional speed averaging; global layer-time throttling | Defaulting off prevents double-smoothing conflicts for users running `smooth-z-wall-speed-plugin` ([SoftFever/OrcaSlicer#16399](https://github.com/SoftFever/OrcaSlicer/issues/16399)) or native Extrusion Rate Smoothing, while offering integrated one-plugin mitigation when enabled. Downward-only capping preserves slow overhang feedrates. |
| **Transition Detection** | Directional sparse-to-solid jump using decoupled `total_solid_e` + `sparse_infill_e` (with 1-layer bridge lookback) | Coupling sensing to `Internal solid infill` only; layer-time deltas; 3D mesh normal scanning | Decoupling sensing from actuation prevents false-positive attenuation on Layer 1 bottom shells (above `;TYPE:Bottom surface`), handles OrcaSlicer's intervening `;TYPE:Internal bridge` layer, and avoids layer-time coupling failures ([SoftFever/OrcaSlicer#5573](https://github.com/SoftFever/OrcaSlicer/issues/5573), [SoftFever/OrcaSlicer#8107](https://github.com/SoftFever/OrcaSlicer/issues/8107)). |
| **Flow Attenuation** | Scale positive XY `ΔE` by `solid_flow_mult` strictly on `target_solid_types \ excluded_surface_types` | Global flow reduction; attenuating `Top surface` / `Bottom surface` | Automates [Prusa Research's Benchy hull-line deck-flow relief](https://help.prusa3d.com/article/the-benchy-hull-line_124745) strictly on flagged internal solid infill, leaving non-transition layers and visible top/bottom surfaces untouched. |
| **Extruder State Tracking (DG3)** | Single shared E-axis (`M82`/`M83`/`G92 E<val>`); `T<n>` matched only as primary opcode | Per-tool `e_state_by_tool` state swapping on `T<n>` | Bambu AMS, Prusa MMU, and ERCF share one physical extruder stepper across `T0`/`T1`; per-tool state swapping corrupts `M82` coordinates prior to `G92 E0`. Restricting `T<n>` parsing to primary opcodes also prevents `M104 T1` / `M109 T0` false triggers. |
| **`M82` Post-Scaling Sync (DG4)** | Local `G92 E<in_e:.5f>` re-sync at safe non-extruding boundary (`m82_resync_mode="local_g92"` default; `"offset_propagate"` fallback) | Mandatory whole-file `M82` coordinate rewriting only | Local `G92` keeps unflagged layers byte-for-byte identical with zero cumulative rounding drift across multi-hundred-MB prints; `"offset_propagate"` remains available for firmwares/macros that override `G92`. |
| **I/O & Memory Model** | Two-pass line streaming (`O(layers)` Pass 1, `O(1)` Pass 2 to sibling temp file) + thumbnail fast-skip | Full-file in-memory `SPLIT_LAYERS` | 150–500 MB OrcaSlicer G-code files expand to 1.5–3 GB RAM if materialized as Python line lists inside the slicing worker thread. Streaming keeps memory bounded (`< 50 MB` RSS). |
| **Idempotency Sentinel** | Header-bounded comment `; HULLGUARD_APPLIED v<semver> cfg=<hash>` after `; HEADER_BLOCK_END` (or pre-Layer-0) | Line-1 injection | Non-Bambu profiles invoke `psGCodePostProcess` on both export and upload. Placing the sentinel after `; HEADER_BLOCK_END` (and scanning the full pre-Layer-0 header) preserves Line-1 slicer markers (`; HEADER_BLOCK_START`, `; generated by OrcaSlicer`) required by Moonraker, OctoPrint, and printer firmwares. |
| **Packaging (DG5)** | Single canonical `.whl` distribution (`src/hullguard/`, `pyproject.toml` in Slice 1) | Hybrid PEP 723 standalone wrapper + `.whl`; C++ extension; third-party runtime deps | Eliminates broken standalone-vs-wheel drift, has zero third-party runtime dependencies (pure Python `>=3.12` stdlib), installs cleanly via OrcaSlicer's bundled `uv`, and runs headlessly under `pytest`. |

---

## 3. System Architecture, Contracts & Data Schemas

### 3.1 Architecture & Module Boundaries

The codebase enforces a strict isolation boundary: `src/hullguard/` core modules (`models`, `config`, `parser`, `analyzer`, `solver`, `rewriter`, `pipeline`, `cli`) import **only the Python `>=3.12` standard library** and have zero dependency on `orca`. Only `src/hullguard/orca_plugin.py` imports `orca`.

```mermaid
flowchart LR
    CLI["cli.py (Standalone CLI / Post-Proc Hook)"] --> Pipe["pipeline.py (Streaming Atomic I/O)"]
    Host["orca_plugin.py (OrcaSlicer 2.5+ Adapter)"] --> Pipe
    Pipe --> P1["analyzer.py (Pass 1 Stream)"]
    P1 --> Lex["parser.py (Dialect-Safe Lexer)"]
    P1 --> Det["solver.py (Transitions + Z-Speed)"]
    Det --> P2["rewriter.py (Pass 2 Stream)"]
    P2 --> Lex
    Cfg["config.py + models.py"] --> P1
    Cfg --> Det
    Cfg --> P2
    Cfg --> Pipe
```

### 3.2 Host Plugin Interface Contract (`orca_plugin.py`)

#### 3.2.1 OrcaSlicer Registration & Lifecycle

OrcaSlicer `2.5.0-dev+` discovers plugin classes decorated with `@orca.plugin` from the installed wheel and invokes `register_capabilities()` at startup:

```python
@orca.plugin
class HullGuardPlugin(orca.base):
    def register_capabilities(self) -> None:
        orca.register_capability(HullGuardCapability)


class HullGuardCapability(orca.slicing.SlicingPipelineCapabilityBase):
    def get_name(self) -> str:
        return "HullGuard"  # Must omit ';' (OrcaSlicer manifest delimiter)

    def get_default_config(self) -> dict[str, Any]:
        return HullGuardConfig().to_dict()

    def execute(self, ctx: orca.slicing.SlicingPipelineContext) -> orca.ExecutionResult:
        ...
```

#### 3.2.2 `execute(ctx)` Contract

- **Required `ctx` Members:**
  - Attributes: `ctx.step`, `ctx.gcode_path: str`.
  - Optional method: `ctx.config_value(key: str)` — strictly for reading OrcaSlicer host slicer settings (e.g., `"gcode_flavor"`), **not** custom `HullGuardConfig` fields.
- **Step Precondition:** If `ctx.step != orca.slicing.Step.psGCodePostProcess`, return `orca.ExecutionResult.success("")` immediately without reading or modifying any file. (OrcaSlicer invokes registered slicing capabilities across pipeline steps; returning `success` avoids logging false skip warnings on non-target steps.)
- **Plugin Configuration Resolution:** Read effective JSON string via `self.get_config() -> str` (OrcaSlicer automatically resolves active preset overrides over global `data_dir()/orca_plugins/config.json`), parse with `json.loads(raw or "{}")`, validate that the decoded value is a JSON object (`dict`), and merge over `self.get_default_config()`.
- **Output (`orca.ExecutionResult`):**
  - `orca.ExecutionResult.success(msg)`: Either non-target step no-op (`msg == ""`) or G-code processed and atomically replaced via `tempfile.NamedTemporaryFile(dir=Path(gcode_path).parent, prefix=".hullguard_", suffix=".tmp", delete=False, mode="w", encoding="utf-8", newline="")` followed by `os.replace(tmp_path, gcode_path)`.
  - `orca.ExecutionResult.skipped(reason)`: File left completely untouched (sentinel already present, `enabled == False`, binary `.bgcode`, volumetric `M200 D>0`, `0` layer markers, or `0` layers flagged and `0` moves speed-capped).
  - `orca.ExecutionResult.failure(orca.PluginResult.RecoverableError, msg)`: Any caught `(ValueError, UnicodeDecodeError, OSError)` (including `json.JSONDecodeError`, config type/bounds validation failure, malformed G-code numbers, or filesystem errors). Any created temp file is removed in a `finally` block; original `ctx.gcode_path` remains intact and OrcaSlicer proceeds with unmodified G-code.
- **Sandbox Policy (`PluginAuditManager`):** OrcaSlicer's `PluginAuditManager` registers the parent directory of `ctx.gcode_path` via `add_scoped_allowed_root(parent_path)` during `psGCodePostProcess`, permitting sibling temp files and `os.replace`. If a host build restricts sibling temp-file creation (`PermissionError`), `execute(ctx)` catches `OSError` and fails safely with `RecoverableError` (never partially truncating `ctx.gcode_path` in place).

### 3.3 Configuration Schema (`HullGuardConfig`)

#### 3.3.1 Dataclass Definition

```python
from dataclasses import dataclass
from typing import Literal

@dataclass(frozen=True)
class HullGuardConfig:
    enabled: bool = True
    # Transition detection
    min_solid_e_mm: float = 15.0             # [0.1, 10000.0] Min internal solid infill ΔE (1.75 mm filament ref)
    solid_jump_ratio: float = 2.5            # [1.1, 50.0]    Trigger if total_solid_e > max(prev_total_solid_e, 0.1) * ratio
    min_prev_sparse_e_mm: float = 0.5        # [0.0, 10000.0] Min sparse infill ΔE on lookback layer to confirm sparse->solid
    propagate_layers: int = 1                # [0, 10]        Non-cascading extra solid layers flagged above each primary trigger
    # Flow attenuation
    enable_flow_attenuation: bool = True
    solid_flow_mult: float = 0.95            # [0.75, 1.00]   Multiplier for internal solid infill ΔE
    m82_resync_mode: Literal["local_g92", "offset_propagate"] = "local_g92"
    target_solid_types: tuple[str, ...] = ("Internal solid infill",)
    excluded_surface_types: tuple[str, ...] = ("Top surface", "Bottom surface")
    # Layer-to-layer outer-wall XY speed ramping (opt-in; compose-safe with smooth-z-wall-speed-plugin)
    enable_speed_smoothing: bool = False
    max_z_speed_step_mm_s: float = 20.0      # [1.0, 500.0]   Max outer-wall speed delta per 0.2 mm reference layer height
    min_outer_wall_speed_mm_s: float = 10.0  # [1.0, 500.0]   Floor for computed speed cap
    min_speed_anchor_layer: int = 1          # [0, 10]        First layer index allowed to anchor downward speed caps (1 excludes Layer 0)
    outer_wall_types: tuple[str, ...] = ("Outer wall",)
    # Diagnostics
    emit_debug_comments: bool = False        # Emit per-layer HullGuard diagnostic comments
```

#### 3.3.2 Validation, Persisted JSON Schema & Precedence

- **Validation (`HullGuardConfig.__post_init__` & `from_mapping`):**
  - Reject non-`Mapping` payloads (e.g., JSON `[]`, `null`, primitives) with `ValueError`.
  - Reject non-`bool` values for boolean fields; require `isinstance(v, int) and not isinstance(v, bool)` for integer fields (`propagate_layers`, `min_speed_anchor_layer`); require `isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)` for float fields; require `isinstance(v, (list, tuple))` of non-empty stripped strings for tuple fields—always raising `ValueError` (never letting `TypeError` escape the `RecoverableError` boundary).
  - Enforce all inclusive bounds annotated above (`ValueError` on violation).
  - Validate `m82_resync_mode in ("local_g92", "offset_propagate")`.
  - Validate `target_solid_types` and `outer_wall_types` are non-empty, and verify `set(target_solid_types).isdisjoint(set(excluded_surface_types))` (raising `ValueError` on overlap so exclusion intent is never ambiguous).
- **JSON Schema & Precedence:**
  - Effective config precedence: `HullGuardConfig` dataclass defaults < global `data_dir()/orca_plugins/config.json` (capability entry) < active OrcaSlicer preset plugin override (merged automatically by OrcaSlicer and returned by `self.get_config()`).
  - `HullGuardConfig.to_dict()` converts tuple fields to `list[str]` for JSON compatibility (`get_default_config()`). `HullGuardConfig.from_mapping(data)` coerces lists to tuples, rejects unknown keys with `ValueError` (fail-closed to catch typos), and computes a deterministic 8-char SHA-256 `config_hash` over canonical sorted JSON for the sentinel comment.
  - Malformed JSON, wrong field types, or out-of-range values raise `ValueError`, which `orca_plugin.py` maps to `RecoverableError` (preserving G-code untouched).

### 3.4 Internal Data Schemas (`models.py`)

```python
from dataclasses import dataclass
from enum import Enum

class ExtrusionMode(Enum):
    ABSOLUTE = "M82"
    RELATIVE = "M83"

class PipelineStatus(Enum):
    APPLIED = "applied"
    SKIPPED = "skipped"

@dataclass(frozen=True)
class LayerStats:
    index: int
    z_height: float | None                # Parsed from ;Z: or ; Z_HEIGHT:
    layer_height: float | None            # Parsed from ;HEIGHT: or ; LAYER_HEIGHT:
    solid_infill_e: float                 # Sum of positive XY ΔE in target_solid_types \ excluded_surface_types
    total_solid_e: float                  # Sum of positive XY ΔE in target_solid_types | excluded_surface_types (excludes bridges)
    sparse_infill_e: float                # Sum of positive XY ΔE in "Sparse infill"
    bridge_e: float                       # Sum of positive XY ΔE in "Bridge" / "Internal bridge"
    outer_wall_nominal_f: float | None    # ΔE-weighted median feedrate (mm/min) of positive XY moves in outer_wall_types

@dataclass
class RewriteState:
    extrusion_mode: ExtrusionMode = ExtrusionMode.ABSOLUTE
    explicit_e_mode: bool = False         # True once M82 or M83 has been seen
    xyz_relative: bool = False            # True when G91 is active, False under G90
    current_type: str = ""                # Active ;TYPE: / ; FEATURE: name (stripped)
    cur_x: float | None = None            # Last known XY nozzle position (for stationary-move check)
    cur_y: float | None = None
    in_e: float = 0.0                     # Cumulative input E (shared physical extruder)
    out_e: float = 0.0                    # Cumulative output E (shared physical extruder)
    needs_m82_resync: bool = False        # True in local_g92 mode when abs(out_e - in_e) > 1e-6
    intended_modal_f: float | None = None # Slicer's last commanded F (mm/min)
    emitted_modal_f: float | None = None  # Actual last F emitted to output G-code (mm/min)

@dataclass
class RewriteCounters:
    moves_flow_scaled: int = 0            # Extruding XY moves scaled by solid_flow_mult != 1.0
    moves_speed_capped: int = 0           # Extruding XY outer-wall moves executing under a cap (target == caps[layer_idx])
    g92_resyncs_emitted: int = 0          # Local G92 E re-sync lines injected in M82 mode

@dataclass(frozen=True)
class PipelineResult:
    status: PipelineStatus
    reason: str
    layers_analyzed: int = 0
    layers_flagged: tuple[int, ...] = ()
    moves_flow_scaled: int = 0
    moves_speed_capped: int = 0
    g92_resyncs_emitted: int = 0
```

### 3.5 G-Code Parsing, Detection, Solving & Mutation Rules

#### 3.5.1 Two-Pass Streaming Pipeline

`PREFLIGHT_CHECK` (`enabled` / `bgcode` / sentinel) → `PASS1_STREAM_ANALYZE` (`O(layers)` RAM, `M200` check) → `PARTITION_Z_SEGMENTS` → `DETECT_TRANSITIONS` → `SOLVE_Z_SPEED_CAPS` → `PASS2_STREAM_REWRITE` (`O(1)` RAM to sibling temp file) → `ATOMIC_REPLACE`

Define `flow_active = cfg.enable_flow_attenuation and cfg.solid_flow_mult < 1.0 and len(flagged_layers) > 0` and `speed_active = any(c is not None for c in speed_caps)`. If `not flow_active and not speed_active`, skip Pass 2 and return `PipelineResult(PipelineStatus.SKIPPED, "No transition layers or speed caps required")` with the original file untouched.

#### 3.5.2 Deterministic State-Machine Invariants

1. **Preflight Checks (`PREFLIGHT_CHECK`):**
   - If `not cfg.enabled`: immediately return `SKIPPED("HullGuard disabled in configuration")`.
   - Inspect the first 4 raw bytes: if `header_bytes.startswith(b"GCDE")` or contains `b"\x00"`, immediately return `SKIPPED("Binary G-code (.bgcode) is unsupported")`.
   - Open the file with `encoding="utf-8-sig", newline=""` consistently across Preflight, Pass 1, and Pass 2 (stripping any leading UTF-8 BOM `\ufeff` and preserving exact line endings). Record the first observed line ending (`"\r\n"` vs `"\n"`, defaulting to `"\n"`) as `line_ending` for all injected lines (sentinel, debug comments, `G92`).
   - Stream lines prior to the first layer marker. If any header line matches `^;\s*HULLGUARD_APPLIED\b`, return `SKIPPED("Already processed by HullGuard")`.
   - Fast-skip lines between `; THUMBNAIL_BLOCK_START`..`; THUMBNAIL_BLOCK_END` (and legacy `; thumbnail begin`..`; thumbnail end`) without regex tokenization in Pass 1, and echo them verbatim without tokenizing in Pass 2.
2. **Dialect-Safe Comment & Layer Lexing:**
   - **Layer marker:** `^;\s*(?:LAYER_CHANGE|CHANGE_LAYER)\b` — increments `layer_idx` (header is `-1`, first layer is `0`) and resets `current_type = ""`.
   - **Z / Layer height:** `^;\s*(?:Z|Z_HEIGHT)\s*:\s*([+-]?(?:\d+\.?\d*|\.\d+))` and `^;\s*(?:HEIGHT|LAYER_HEIGHT)\s*:\s*([+-]?(?:\d+\.?\d*|\.\d+))`.
   - **Feature type:** `^;\s*(?:TYPE|FEATURE)\s*:\s*(.+?)\s*$` sets `current_type = match.group(1)`.
   - **Boundary resets:** Reset `current_type = ""` upon matching `^;\s*(?:WIPE_START|WIPE_END|CP TOOLCHANGE START|EXECUTABLE_BLOCK_END)\b` so wipe, toolchange, and end-G-code moves never inherit the previous feature type. (OrcaSlicer also emits `;TYPE:Custom` / `; FEATURE: Custom` before Machine End G-code, which already exits `target_solid_types`.)
   - **Token parsing:** Strip inline `;...` comments before parsing the code segment, preserving exact original trailing comments and line endings. Support case-insensitive and zero-padded opcodes (`G0`/`G00`, `G1`/`G01`, `G2`/`G02`, `G3`/`G03`, `G90`, `G91`, `G92`, `M82`/`M082`, `M83`/`M083`, `M200`, primary-opcode `T<n>`), optional line numbers (`N<digits>`), and leading-dot floats (`E.5`, `E-.5`). On recognized motion/`G92`/`M200` commands, split word tokens and parse numeric suffixes with `float(...)` so malformed tokens like `G1 X10 Eabc` deterministically raise `ValueError`.
3. **Header Initialization & Extrusion Mode / Reset Rules:**
   - Both Pass 1 and Pass 2 **must** process `header` lines (`layer_idx == -1`) sequentially to initialize `extrusion_mode`, `explicit_e_mode`, `xyz_relative`, `in_e`, `out_e`, `cur_x`, `cur_y`, `intended_modal_f`, and `emitted_modal_f`, while never scaling `E` or capping `F` inside `header`.
   - `M82` → `extrusion_mode = ABSOLUTE; explicit_e_mode = True`; `M83` → `extrusion_mode = RELATIVE; explicit_e_mode = True`.
   - `G90` → `xyz_relative = False` (and `extrusion_mode = ABSOLUTE` if `not explicit_e_mode`). `G91` → `xyz_relative = True` (and `extrusion_mode = RELATIVE` if `not explicit_e_mode`). Relative XYZ positioning applies under **both** `M82` and `M83`.
   - `M200` with `D<val>` where `val > 0` → abort Pass 1 and return `SKIPPED("Volumetric extrusion (M200) is unsupported")`.
   - `G92` → if `E<val>` is present, set `in_e = val`, `out_e = val`, `needs_m82_resync = False`; if `X<val>` / `Y<val>` are present, update `cur_x` / `cur_y` accordingly. A `G92` lacking `E` (e.g., `G92 X0 Y0`) does **not** alter `in_e` or `out_e`.
   - `T<n>` matched **only** when `T<n>` is the primary line opcode (never as a parameter to `M104`/`M109`/etc., ignoring `T-1`): preserves shared `(in_e, out_e)` without resetting or swapping per-tool counters.
4. **Motion Classification & Pass-1 Statistics (`PASS1_STREAM_ANALYZE`):**
   - On **every** `G0`/`G1`/`G2`/`G3` (in both Pass 1 and Pass 2):
     - If explicit `F` is present, update `intended_modal_f = line_f`.
     - If `E` is present, compute `delta_e = e_val` if `RELATIVE` else `(e_val - in_e)` and update `in_e = (in_e + e_val)` if `RELATIVE` else `e_val`.
     - Determine XY displacement before updating `cur_x`/`cur_y`: in `xyz_relative` mode, move has XY displacement iff `(x_val is not None and x_val != 0.0) or (y_val is not None and y_val != 0.0)` and update `cur_x = (cur_x or 0.0) + x_val` (when `x_val is not None`, likewise `cur_y`); in absolute XYZ mode, move has XY displacement iff `(x_val is not None and (cur_x is None or x_val != cur_x)) or (y_val is not None and (cur_y is None or y_val != cur_y))` and update `cur_x = x_val` / `cur_y = y_val` whenever `X`/`Y` appears on **any** `G0`–`G3` move (extruding or travel).
   - **Extruding XY move:** command is `G1`, `G2`, or `G3`; has `E` with `delta_e > 0`; and either (a) is an arc move (`G2`/`G3` with `I`, `J`, or `R`) or (b) has non-zero XY displacement. Pure retractions/deretractions (`delta_e <= 0` or no XY/arc displacement) and stationary prime blobs (`ΔX == 0 and ΔY == 0`) are excluded.
   - Accumulate per layer: `solid_infill_e` (`current_type in target_solid_types and current_type not in excluded_surface_types`), `total_solid_e` (`current_type in target_solid_types | excluded_surface_types`, **excluding** `"Bridge"` and `"Internal bridge"` so sloped-deck bridge layers with co-located sparse infill do not mask the deck jump), `sparse_infill_e` (`current_type == "Sparse infill"`), `bridge_e` (`current_type in {"Bridge", "Internal bridge"}`), and `(intended_modal_f, delta_e)` samples for moves in `outer_wall_types` where `intended_modal_f is not None`.
   - Compute `outer_wall_nominal_f` as the **`ΔE`-weighted median** of `(f, delta_e)` samples (deterministic: sort by `f`, pick first `f` where cumulative weight `>= 0.5 * total_weight`), or `None` if no qualifying outer-wall moves exist.
5. **Monotonic-Z Segment Partitioning (`PARTITION_Z_SEGMENTS`):**
   - Partition `list[LayerStats]` into contiguous segments whenever `stats[i].z_height is not None and prev_z is not None and stats[i].z_height < prev_z` (supporting OrcaSlicer `By Object` sequential printing without bleeding state across objects). Both `detect_transition_layers(stats, cfg)` and `compute_smoothed_outer_feeds(stats, cfg)` accept full-plate `stats`, invoke `partition_z_segments(stats)` internally, and return global-indexed results (`set[int]` of `LayerStats.index` values and a flat `list[float | None]` aligned 1:1 with `stats`).
6. **Sparse-to-Solid Transition Detection (`DETECT_TRANSITIONS`):**
   - For each segment `seg` and each segment-local index `i >= 1` (never flagging segment Layer `0`):
     - Determine lookback sparse layer `prev_idx`: `i - 1` if `seg[i - 1].sparse_infill_e >= cfg.min_prev_sparse_e_mm`; else `i - 2` if `i >= 2` and `seg[i - 1].bridge_e > 0.0` and `seg[i - 2].sparse_infill_e >= cfg.min_prev_sparse_e_mm`; else `None` (no sparse predecessor).
     - `i` is a **primary trigger** iff `prev_idx is not None`, `seg[i].solid_infill_e >= cfg.min_solid_e_mm`, and `seg[i].total_solid_e > max(seg[prev_idx].total_solid_e, 0.1) * cfg.solid_jump_ratio`.
   - **Non-cascading propagation:** Freeze `primary` segment-local indices first. For each `i in primary`, add global `seg[i].index` to `flagged`, then iterate `offset` in `1 .. cfg.propagate_layers`: if `i + offset < len(seg)` and `seg[i + offset].solid_infill_e >= cfg.min_solid_e_mm`, add global `seg[i + offset].index` to `flagged`; otherwise break out of propagation for `i`.
7. **Downward-Only Layer-to-Layer Outer-Wall Speed Solver (`SOLVE_Z_SPEED_CAPS`):**
   - If `not cfg.enable_speed_smoothing`: return `[None] * len(stats)`.
   - Define `ref_step_f = cfg.max_z_speed_step_mm_s * 60.0` and `min_f = cfg.min_outer_wall_speed_mm_s * 60.0`. For a layer `L`, define `step_f(L) = ref_step_f * ((L.layer_height if (L.layer_height is not None and L.layer_height > 0.0) else 0.2) / 0.2)`. The physical step budget between adjacent layers `seg[k - 1]` and `seg[k]` is `step_f(seg[k])` in **both** forward (`k - 1 → k`) and backward (`k → k - 1`) passes.
   - For each segment `seg`:
     - Initialize `work[i] = max(seg[i].outer_wall_nominal_f, min_f)` if `seg[i].outer_wall_nominal_f is not None` else `None` (floor clamping happens **before** propagation so extreme overhangs do not pull neighbors below `min_f + step`).
     - If `len(seg) <= cfg.min_speed_anchor_layer`: emit `[None] * len(seg)` for this segment.
     - **Forward pass (`i` in `range(cfg.min_speed_anchor_layer, len(seg))`):** Start with `last_val = None; gap_step = 0.0`. On each `i`: if `last_val is not None`, add `step_f(seg[i])` to `gap_step`. If `work[i] is not None`: if `last_val is not None`, set `work[i] = min(work[i], last_val + gap_step)`; then unconditionally set `last_val = work[i]; gap_step = 0.0`. (Layers `< cfg.min_speed_anchor_layer`, e.g., Layer `0` bed adhesion, never seed `last_val`; leading `None` layers safely wait until the first non-`None` layer.)
     - **Backward pass (`i` in `range(len(seg) - 1, cfg.min_speed_anchor_layer - 1, -1)`):** Start with `last_val = None; gap_step = 0.0`. On each `i`: if `last_val is not None`, add `step_f(seg[i + 1])` to `gap_step`. If `work[i] is not None`: if `last_val is not None`, set `work[i] = min(work[i], last_val + gap_step)`; then unconditionally set `last_val = work[i]; gap_step = 0.0`.
     - **No-self-cap projection:** Set final `seg_caps[i] = work[i]` iff `work[i] is not None`, `seg[i].outer_wall_nominal_f is not None`, and `work[i] < seg[i].outer_wall_nominal_f - 1.0`; else `seg_caps[i] = None`. Uniform layers with no Z-speed transition therefore receive `None` and zero feedrate edits.
8. **Pass-2 Flow Attenuation, `M82` Re-Sync & Modal `F` Rewriting (`PASS2_STREAM_REWRITE`):**
   - **Sentinel insertion:** Emit `; HULLGUARD_APPLIED v<__version__> cfg=<config_hash><line_ending>` immediately after `; HEADER_BLOCK_END` (or immediately before the first layer marker if no `; HEADER_BLOCK_END` exists), preserving Line 1 verbatim.
   - **Debug comments:** When `cfg.emit_debug_comments` is `True`, emit `; HULLGUARD_DEBUG layer=<idx> flagged=<0|1> solid_e=<val:.3f> cap_f=<val:.1f|none><line_ending>` immediately after each layer-change line using `layer_stats[layer_idx].solid_infill_e`.
   - **Deterministic `local_g92` flush boundary (`m82_resync_mode == "local_g92"`):** Whenever `extrusion_mode == ABSOLUTE` and `needs_m82_resync` is `True`, emit `G92 E<norm(in_e):.5f><line_ending>` immediately **before** emitting any line that exits `target_solid_types` or switches extrusion mode—specifically: a `;TYPE:` / `; FEATURE:` line naming a type outside `target_solid_types`, a `;LAYER_CHANGE` / `; CHANGE_LAYER` line, a boundary-reset marker (`WIPE_START`, `WIPE_END`, `CP TOOLCHANGE START`, `EXECUTABLE_BLOCK_END`), `M83`, or `G91` when `not explicit_e_mode`—then reset `out_e = in_e; needs_m82_resync = False` and increment `counters.g92_resyncs_emitted`. (Because flush happens *before* `;LAYER_CHANGE`, unflagged Layer `N + 1` remains byte-for-byte identical.)
   - **Flow attenuation (executed on EVERY `G0`/`G1`/`G2`/`G3` containing `E`):**
     - Compute `delta_e = e_val` if `RELATIVE` else `e_val - in_e`; update `in_e = (in_e + e_val)` if `RELATIVE` else `e_val`.
     - `scale = cfg.solid_flow_mult` iff `cfg.enable_flow_attenuation` and `layer_idx in flagged_layers` and `current_type in cfg.target_solid_types` and `current_type not in cfg.excluded_surface_types` and `is_extruding_xy_move`; else `1.0`. If `scale != 1.0`, increment `counters.moves_flow_scaled`.
     - `new_delta = delta_e * scale`; `out_e = out_e + new_delta`; `emitted_e = new_delta` if `RELATIVE` else `out_e`.
     - If `extrusion_mode == ABSOLUTE` and `cfg.m82_resync_mode == "local_g92"` and `abs(out_e - in_e) > 1e-6`: set `needs_m82_resync = True`.
     - Under `m82_resync_mode == "offset_propagate"`, never inject `G92`; rewrite every subsequent `E` token in `ABSOLUTE` mode (including retractions with `scale == 1.0`) whenever `abs(out_e - e_val) > 1e-6` until the slicer's next `G92 E`.
     - Rewrite `E` using `norm(v) = 0.0 if abs(v) < 1e-9 else v` formatted as `:.5f` whenever `scale != 1.0` or (`ABSOLUTE` and `abs(out_e - e_val) > 1e-6`).
   - **Modal `F` capping & restoration (bypassed completely if `not cfg.enable_speed_smoothing`):**
     - On any `G0`/`G1`/`G2`/`G3`, let `line_f` be the move's explicit `F` value (or `None`). If `line_f is not None`, update `intended_modal_f = line_f`.
     - Determine `target`: if `layer_idx >= 0`, `current_type in cfg.outer_wall_types`, `is_extruding_xy_move`, `speed_caps[layer_idx] is not None`, `intended_modal_f is not None`, and `intended_modal_f > speed_caps[layer_idx] + 1.0`, then `target = speed_caps[layer_idx]` and increment `counters.moves_speed_capped`; else `target = intended_modal_f`.
     - If `target is None`: leave `F` untouched.
     - Else if `line_f is not None`:
       - If `abs(line_f - target) > 0.5`: replace `F<line_f>` in the code segment (strictly before any `;` comment) with `F<target:.1f>` and set `emitted_modal_f = target`.
       - Else: preserve original `F` token verbatim and set `emitted_modal_f = line_f`.
     - Else (`line_f is None`):
       - If `emitted_modal_f is None or abs(target - emitted_modal_f) > 0.5`: insert ` F<target:.1f>` at the end of the code segment (strictly before any inline `;` comment and newline) and set `emitted_modal_f = target`.

### 3.6 Internal Module, I/O & CLI Contracts

- **Core Public APIs (`src/hullguard/`):**
  - `parser.parse_line(line: str) -> ParsedLine`
  - `analyzer.analyze_stream(lines: Iterable[str], cfg: HullGuardConfig) -> tuple[list[LayerStats], str | None]` (second element is skip reason if `M200` detected)
  - `solver.partition_z_segments(stats: Sequence[LayerStats]) -> list[list[LayerStats]]`
  - `solver.detect_transition_layers(stats: Sequence[LayerStats], cfg: HullGuardConfig) -> set[int]`
  - `solver.compute_smoothed_outer_feeds(stats: Sequence[LayerStats], cfg: HullGuardConfig) -> list[float | None]`
  - `rewriter.rewrite_stream(lines: Iterable[str], layer_stats: Sequence[LayerStats], flagged_layers: set[int], speed_caps: Sequence[float | None], cfg: HullGuardConfig, version: str, line_ending: str = "\n", counters: RewriteCounters | None = None) -> Iterator[str]`
  - `pipeline.process_gcode_file(path: Path, cfg: HullGuardConfig, output_path: Path | None = None) -> PipelineResult` (when `output_path` is provided and status is `SKIPPED`, copies `path` verbatim to `output_path`; when `output_path is None`, performs atomic sibling temp-file replacement in place only on `APPLIED`).
- **Standalone CLI (`python -m hullguard.cli`):**
  - Input modes (mutually exclusive): either positional `<gcode_path>` (implies `--in-place`, compatible with OrcaSlicer standard post-processing scripts) **or** `--in <input.gcode>` paired with either `--out <output.gcode>` or `--in-place`.
  - Optional flags: `--config <json_path>`, `--enable-speed-smoothing`, `--solid-flow-mult <float>`, `--verify-idempotent` (re-runs `process_gcode_file()` in place on the produced output file and asserts `PipelineStatus.SKIPPED` + byte-for-byte identity).
  - Exit codes: `0` on `APPLIED` or `SKIPPED`, `1` on recoverable input/config error, `2` on CLI argument error.
- **Version Source of Truth:** `hullguard.__version__ = "1.0.0"` aligned with `[project].version` in `pyproject.toml`.

---

## 4. Failure Modes & Edge Cases

| Scenario | Trigger / Input Condition | Expected System Behavior |
| --- | --- | --- |
| **Double Execution (Idempotency)** | Non-Bambu export followed by upload invokes `psGCodePostProcess` twice | Pre-Layer-0 header scan detects `^;\s*HULLGUARD_APPLIED\b` (ignoring optional UTF-8 BOM `\ufeff`); returns `ExecutionResult.skipped(...)` immediately with zero file modification. |
| **Header / Firmware Compatibility** | Moonraker, OctoPrint, or firmware inspects Line 1 (`; HEADER_BLOCK_START` / `; generated by OrcaSlicer`) | Sentinel is inserted after `; HEADER_BLOCK_END` (or immediately before the first layer marker), leaving Line 1 untouched verbatim. |
| **Binary G-Code (`.bgcode`)** | User enables binary G-code export (`b"GCDE"` header) | Preflight 4-byte magic check detects `b"GCDE"` and returns `ExecutionResult.skipped("Binary G-code (.bgcode) is unsupported")` cleanly (not an error). |
| **Missing Layer Markers** | G-code lacks both `;LAYER_CHANGE` and `; CHANGE_LAYER` | `len(stats) == 0`; returns `ExecutionResult.skipped("No layer markers found")`; file untouched. |
| **Bambu Lab G-Code Flavor** | Bambu profile emits `; CHANGE_LAYER`, `; Z_HEIGHT:`, `; LAYER_HEIGHT:`, `; FEATURE:` | Dialect-safe regexes parse layer boundaries, heights, and feature types identically to Klipper/Marlin profiles. |
| **Malformed G-Code / I/O Error** | Corrupted float (`G1 X10 Eabc`), invalid JSON config, or `OSError` | Caught as `(ValueError, UnicodeDecodeError, OSError)`; temp file unlinked in `finally`; returns `RecoverableError`; original file intact. |
| **Header `M83` Relative Mode** | Start G-code sets `M83` once before Layer 0 | Both Pass 1 and Pass 2 scan `header` before Layer 0, initializing `ExtrusionMode.RELATIVE` so `ΔE` is parsed accurately. |
| **Arc Fitting (`G2`/`G3`)** | Curved outer walls or solid infill emitted as `G2`/`G3` with `I`/`J`/`R` and `E` | Parser handles `G2`/`G3` identically to `G1` for `ΔE` accounting, flow scaling, and opt-in speed capping; `I`/`J`/`R` tokens preserved verbatim. |
| **Modal Feedrate Bleed & Explicit `F`** | Outer wall capped to `F2400`, followed by (a) explicit `F5000` outer-wall move or (b) `Inner wall` move omitting `F` | (a) Explicit `F5000` is compared against `target (2400)` and rewritten to `F2400.0`; (b) omitted `F` on `Inner wall` detects `emitted_modal_f (2400) != intended_modal_f (6000)` and injects `F6000.0` strictly before any `;` comment. |
| **Single-Extruder AMS / MMU & `M104 T1`** | `T0`/`T1` toolchanges on single-extruder AMS, or `M104 S220 T1` preheat | Single shared E-axis avoids `M82` corruption; `M104 T1` is ignored for toolchange parsing; prime/wipe towers (`Prime tower` / `Wipe tower`) are excluded via allowlist. |
| **Non-Zero `G92 E` vs `G92 X0 Y0`** | `G92 E12.5` vs `G92 X0 Y0` (no `E` token) | `G92 E12.5` resets `in_e = out_e = 12.5` and clears `needs_m82_resync`; `G92 X0 Y0` leaves `in_e`/`out_e` unchanged. |
| **Bottom Shell & Intervening Bridge** | Layer 0 is `Bottom surface`, Layer 1 is `Internal solid infill`; deck has `Sparse infill` → `Internal bridge` → `Internal solid infill` | Layer 1 has no sparse-infill predecessor so bottom shell is **never** attenuated; 1-layer bridge lookback detects sparse infill under `Internal bridge` and flags the solid deck layer. |
| **Variable Layer Heights** | `;HEIGHT:` / `; LAYER_HEIGHT:` varies from `0.08` mm to `0.28` mm | Transition detection evaluates extruded volume (`ΔE`) directly. When speed smoothing is enabled, `step_f` deterministically scales by `(layer_height or 0.2) / 0.2` so sheen gradients remain physically uniform per mm of Z. |
| **Sequential Printing (`By Object`)** | Z resets from `48.0 mm` back to `0.2 mm` for Object 2 | `partition_z_segments()` splits on `z_height[i] < z_height[i-1]`, isolating transition detection and speed smoothing per object. |
| **Layer 0 Bed Adhesion & `None` Gaps** | Layer 0 prints at `F1800` (30 mm/s); raft/support layer has no outer walls (`None`) | `min_speed_anchor_layer = 1` prevents Layer 0 from dragging upper layers down; solver bridges `None` gaps cleanly without `TypeError` and applies `min_f` floor before propagation. |
| **Visible Surface Exclusion** | Flagged transition layer contains `Internal solid infill` alongside `Top surface` / `Bottom surface` | Only `target_solid_types \ excluded_surface_types` receive `solid_flow_mult`; `Top surface` and `Bottom surface` remain at `scale = 1.0`. |
| **`M82` Drift & Pure Retractions** | `M82` file scales Layer 40 by `0.95` followed by retraction `G1 E-0.8` and unflagged Layer 41 | Default `local_g92` emits `G92 E<in_e:.5f>` at the first non-extruding boundary after the attenuated block, leaving Layer 41 untouched; `offset_propagate` shifts all subsequent `E` tokens (including retractions with `scale = 1.0`) to preserve exact retraction and layer `ΔE`. |
| **Preview / Time Estimate Desync** | Non-Bambu profile runs `psGCodePostProcess` at export time | Expected OrcaSlicer host behavior ([SoftFever/OrcaSlicer#10814](https://github.com/SoftFever/OrcaSlicer/issues/10814), [SoftFever/OrcaSlicer#17139](https://github.com/SoftFever/OrcaSlicer/issues/17139)); plugin does not attempt UI refresh and reports status via `ExecutionResult.success()`. |

---

## 5. Atomic Implementation Slices

Execute in strict sequential order. Each slice must pass its deterministic verification command before advancing.

| Slice | Goal & Scope | Target Repo File Paths | Deterministic Verification Command |
| --- | --- | --- | --- |
| **Slice 1: Project Scaffold, Core Schemas & Config Validation** | Bootstrap `pyproject.toml` (`[build-system]`, `pythonpath = ["src"]`, `dev` extras), `HullGuardConfig` (including `from_mapping`/`to_dict`/`config_hash` + `ValueError`/`isfinite`/non-`bool`/disjointness validation), and `models.py` (`LayerStats`, `RewriteState`, `ExtrusionMode`, `PipelineResult`). | `Create` `pyproject.toml`<br>`Create` `src/hullguard/__init__.py`<br>`Create` `src/hullguard/models.py`<br>`Create` `src/hullguard/config.py`<br>`Create` `tests/test_config.py` | `pytest -q tests/test_config.py` |
| **Slice 2: Dialect-Safe Lexer & Streaming Pass-1 Analyzer** | Implement comment-safe lexer (`G0`–`G3`, `G90`/`G91`, `G92`, `M82`/`M83`, `M200`, primary-opcode `T<n>`, leading-dot floats, zero-padded opcodes, both Klipper/Marlin and Bambu comment dialects, thumbnail fast-skip) and streaming `analyze_stream()` with header state init, stationary-XY exclusion, and `ΔE`-weighted median. | `Create` `src/hullguard/parser.py`<br>`Create` `src/hullguard/analyzer.py`<br>`Create` `tests/fixtures/benchy_klipper.gcode`<br>`Create` `tests/fixtures/benchy_bambu.gcode`<br>`Create` `tests/test_analyzer.py` | `pytest -q tests/test_analyzer.py` |
| **Slice 3: Z-Segmenter, Transition Detector & Z-Speed Solver** | Implement `partition_z_segments()`, directional sparse-to-solid `detect_transition_layers()` (bridge lookback, bottom-shell exclusion, non-cascading `propagate_layers`), and opt-in `compute_smoothed_outer_feeds()` (pre-pass floor clamp, Layer-0 anchor exclusion, `None`-gap bridging, height-normalized steps, no-self-cap projection). | `Create` `src/hullguard/solver.py`<br>`Create` `tests/test_solver.py` | `pytest -q tests/test_solver.py` |
| **Slice 4: Streaming Pass-2 Rewriter (`M82`/`M83`, `G92`, Modal `F`)** | Implement streaming `rewrite_stream()` with header-bounded sentinel placement, debug comments, `local_g92` & `offset_propagate` `M82` modes, retraction `E` preservation, `G2`/`G3` arcs, `-0.0` normalization, and feature-gated explicit/omitted modal `F` restoration before inline `;` comments. | `Create` `src/hullguard/rewriter.py`<br>`Create` `tests/test_rewriter.py` | `pytest -q tests/test_rewriter.py` |
| **Slice 5: End-to-End Streaming Pipeline, Atomic I/O & Standalone CLI** | Wire `process_gcode_file()` with `.bgcode` check, header sentinel scan, sibling `NamedTemporaryFile` atomic replace + `finally` cleanup, zero-change skip, and cross-platform `hullguard.cli` (positional `<gcode_path>` or `--in`/`--out`/`--in-place`, `--verify-idempotent`). | `Create` `src/hullguard/pipeline.py`<br>`Create` `src/hullguard/cli.py`<br>`Create` `tests/test_pipeline_e2e.py` | `pytest -q tests/test_pipeline_e2e.py && PYTHONPATH=src python -c "import subprocess, sys, tempfile, pathlib; p = pathlib.Path(tempfile.mkdtemp()) / 'out.gcode'; subprocess.run([sys.executable, '-m', 'hullguard.cli', '--in', 'tests/fixtures/benchy_klipper.gcode', '--out', str(p), '--verify-idempotent'], check=True)"` |
| **Slice 6: OrcaSlicer Plugin Adapter & Wheel Packaging** | Implement `@orca.plugin` `HullGuardPlugin(orca.base)` and `HullGuardCapability(orca.slicing.SlicingPipelineCapabilityBase)` (`get_name`, `get_default_config`, `get_config`, `execute`), mockable `orca` host bridge tests, and final OrcaSlicer wheel metadata in `pyproject.toml`. | `Create` `src/hullguard/orca_plugin.py`<br>`Modify` `src/hullguard/__init__.py`<br>`Modify` `pyproject.toml`<br>`Create` `tests/test_orca_plugin.py` | `pytest -q tests/ && python -m build --wheel` |

---

## 6. Verification Strategy, NFRs & Acceptance Criteria

### 6.1 Quantitative Correctness Invariants

- **Extrusion Conservation:** On unflagged layers, per-move `ΔE` deviation must be `< 1e-4 mm` (and byte-for-byte identical under default `m82_resync_mode="local_g92"`). On flagged layers, `Internal solid infill` total `ΔE` equals `original_solid_e * solid_flow_mult` within `±0.1%`, while `Top surface` and `Bottom surface` `ΔE` remain unchanged (`0.0` delta).
- **Zero Modal Feedrate Bleed:** When `enable_speed_smoothing=True`, every non-outer-wall move following a capped outer-wall block executes at the slicer's exact `intended_modal_f` within `±0.5 mm/min`; when `enable_speed_smoothing=False`, zero `F` tokens are modified or injected anywhere in the file.
- **Idempotency:** Running `process_gcode_file()` twice produces `PipelineStatus.APPLIED` then `PipelineStatus.SKIPPED` with byte-for-byte identical output.
- **Fixture Matrix:** `tests/fixtures/` must cover both Klipper/Marlin and Bambu dialects, `M82` and `M83` header initialization, `G2`/`G3` arcs, `G92 E<non-zero>` and `G92 X0 Y0`, `M104 T1` + `T1`, `;TYPE:Bottom surface` → `Internal solid infill` (must NOT flag), `Sparse infill` → `Internal bridge` → `Internal solid infill` (MUST flag), `Top surface` co-located on a flagged layer, `By Object` Z-reset, inline `;` comments on moves omitting `F`, `.bgcode` magic header, and `M200 D1.75`.

### 6.2 Non-Functional Requirements (Performance & Memory)

- **Peak Memory Ceiling:** `< 50 MB` additional RSS for a `100 MB` (`~3M` lines) G-code file (verified via a synthetic streaming benchmark test using `tracemalloc`).
- **Latency Ceiling:** `< 5.0 s` wall-clock runtime on a `100 MB` G-code file on modern desktop hardware (Apple Silicon / x86-64 CPython `>=3.12`).

### 6.3 Physical Print Validation Gate (Pre-Release Benchy Check)

Before tagging `v1.0.0`, slice a standard 3DBenchy (`0.20 mm` layer height, `15%` Gyroid sparse infill, PLA, 1.75 mm) in OrcaSlicer with HullGuard enabled (both default `enable_speed_smoothing=False` and `enable_speed_smoothing=True`):

1. Confirm the deck transition layers (immediately above the hull cavity) are flagged and Layer 1–2 bottom shell layers are **not** flagged.
2. Confirm visually and with calipers (`±0.02 mm`) reduced outward bulge along the exterior hull line compared to an unmodified baseline print, with zero top-surface pilling on the deck.

---

## 7. Packaging Manifest, Operational Risks & Open Questions

### 7.1 Wheel Packaging Contract (`pyproject.toml`)

- **Build Backend:** `[build-system] requires = ["hatchling>=1.24"]`, `build-backend = "hatchling.build"` (build-time only; zero runtime dependencies in `[project].dependencies = []`, with `pytest` and `build` declared in `[project.optional-dependencies] dev`).
- **OrcaSlicer Wheel Discovery & Layout:** Expose `HullGuardPlugin` at package top level (`src/hullguard/__init__.py` guarded with `try/except ImportError` so headless CLI/test imports succeed without the `orca` host module). Standard `[project]` fields (`name`, `version`, `description`, `authors`, `requires-python = ">=3.12"`, `dependencies = []`) populate `.dist-info/METADATA`, which OrcaSlicer's `PluginCatalog` reads directly. Sideloaded wheels are placed individually inside `data_dir()/orca_plugins/HullGuard/hullguard-<version>-py3-none-any.whl` per [SoftFever/OrcaSlicer#14530](https://github.com/SoftFever/OrcaSlicer/pull/14530).

### 7.2 Operational Risks & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| **Upstream OrcaSlicer `2.5.0-dev` API churn** | Plugin hook or `PythonPluginBase` method signatures may shift before 2.5.0 stable release. | Isolate all `orca` imports strictly inside `src/hullguard/orca_plugin.py`; core pipeline and CLI remain 100% host-independent. |
| **Custom firmware `G92` macro conflicts** | Some Klipper/Marlin macros override `G92` and may react unexpectedly to injected `G92 E<val>`. | Expose `m82_resync_mode="offset_propagate"` fallback; note modern OrcaSlicer profiles default to `M83` where `G92` injection is never needed. |
| **2.85 mm filament / large nozzles** | `min_solid_e_mm = 15.0` is calibrated for 1.75 mm linear filament (`~36 mm³`). | Document calibration in config comments and allow user tuning via `min_solid_e_mm`. |
| **Steep overhangs labeled `Overhang wall`** | OrcaSlicer labels steep outer hull overhangs `;TYPE:Overhang wall`, separate from `;TYPE:Outer wall`. | Generalize `outer_wall_types` as a tuple so users enabling speed smoothing can opt in to `("Outer wall", "Overhang wall")` if desired. |

### 7.3 Open Questions & v1.1 Carry-Overs

No open questions block `v1.0.0` implementation (architectural decision gates DG1–DG5 are resolved). Items intentionally deferred for `v1.1` evaluation after real-print Benchy telemetry:

- Per-object `By Layer` plate partitioning via `; printing object` / `EXCLUDE_OBJECT_START` / `M486` markers.
- Graduated flow-relief decay profiles (`attenuation_decay_layers`) ramping linearly from `solid_flow_mult` back to `1.0` across thick solid decks.

---

## Appendix A: Glossary & G-Code Quick Reference

- **Benchy Hull Line:** A well-known horizontal ridge/sheen band on the 3DBenchy test model occurring at the deck height where interior infill shifts abruptly from sparse infill to solid layers ([Prusa Research explanation](https://help.prusa3d.com/article/the-benchy-hull-line_124745)).
- **FDM (Fused Deposition Modeling):** Extrusion-based 3D printing depositing melted thermoplastic filament layer by layer.
- **Bambu vs. Non-Bambu Hook Lifecycle:** In OrcaSlicer, Bambu Lab printer profiles run `psGCodePostProcess` during slicing before preview/upload, whereas Non-Bambu profiles invoke it during G-code export and again on network upload (causing preview/time-estimate desyncs and requiring idempotency).
- **Manifest `;` Delimiter Rule:** OrcaSlicer's plugin manifest serializes capability identifiers using `;` as a separator; capability names containing `;` break plugin lookup.
- **Key G-Code Commands & Tokens:**
  - `G0` / `G1` — Linear travel / extrusion moves; `G2` / `G3` — Clockwise / counter-clockwise arc moves (Arc Fitting, using center offsets `I`/`J` or radius `R`).
  - `E<mm>` — Filament extrusion coordinate in linear mm (`ΔE` = per-move filament consumed).
  - `F<mm/min>` — Modal feedrate (persists across subsequent moves until another `F` is issued; `mm/min = mm/s * 60`).
  - `M82` / `M83` — Absolute vs. relative extruder (`E`) coordinate mode.
  - `G90` / `G91` — Absolute vs. relative axis positioning mode.
  - `G92 E<val>` — Resets the firmware's tracked extruder position to `<val>` without moving the stepper.
  - `M200 D<val>` — Volumetric extrusion mode (`E` specified in `mm³` instead of linear `mm`).
  - `T<n>` — Toolchange command selecting extruder/filament slot `n` (distinct from `T<n>` parameters on temperature commands `M104`/`M109`).
- **OrcaSlicer Metadata Comments:** `;LAYER_CHANGE` / `; CHANGE_LAYER` (new Z layer), `;Z:` / `; Z_HEIGHT:` (layer Z in mm), `;HEIGHT:` / `; LAYER_HEIGHT:` (layer thickness in mm), `;TYPE:` / `; FEATURE:` (active extrusion feature such as `Outer wall`, `Internal solid infill`, `Sparse infill`, `Internal bridge`, `Top surface`, `Bottom surface`).
