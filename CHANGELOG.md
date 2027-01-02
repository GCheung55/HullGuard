# Changelog

All notable changes to HullGuard are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Repository-side Codecov configuration ([`codecov.yml`](codecov.yml)) enforcing `require_ci_to_pass: true`, `informational: true` project/patch checks (`target: auto`, `threshold: 1%`), and explicit PR comment settings ([#48](https://github.com/GCheung55/HullGuard/issues/48)).

### Changed
- Updated `HullGuardCapability.get_name()` in [`src/hullguard/orca_plugin.py`](src/hullguard/orca_plugin.py) from `"HullGuard - Post Processor"` to `"HullGuard - Post-Processor"` along with matching tests and documentation.
- Updated [`.github/workflows/ci.yml`](.github/workflows/ci.yml) `test-and-build` job to check out full history (`fetch-depth: 0`), pass `disable_search: true` alongside `files: coverage.xml`, retain `fail_ci_if_error: false`, and run Codecov upload at the end of the job ([#48](https://github.com/GCheung55/HullGuard/issues/48)).

### Fixed
- Used `curl --form-string "metadata=$metadata"` instead of `-F` in [`.github/workflows/publish-orcacloud.yml`](.github/workflows/publish-orcacloud.yml) so semicolons in `docs/orca-cloud.md` or release notes do not truncate the JSON metadata payload.

## [0.0.5] - 2026-12-15

### Added
- Automated OIDC OrcaCloud publishing workflow ([`.github/workflows/publish-orcacloud.yml`](.github/workflows/publish-orcacloud.yml)) triggered on published GitHub releases, plus repository-managed OrcaCloud listing copy in [`docs/orca-cloud.md`](docs/orca-cloud.md) ([#21](https://github.com/GCheung55/HullGuard/issues/21)).
- Package entrypoint `python -m hullguard` (`src/hullguard/__main__.py`), CLI `-V` / `--version` flag, and `pytest-cov` branch coverage configuration ([#34](https://github.com/GCheung55/HullGuard/issues/34)).
- Codecov coverage upload in CI and coverage badge in `README.md` ([#40](https://github.com/GCheung55/HullGuard/issues/40)).
- Ruff linting/formatting, mypy static type checking, `lint-and-typecheck` CI job, PEP 561 [`src/hullguard/py.typed`](src/hullguard/py.typed) marker, and [`.pre-commit-config.yaml`](.pre-commit-config.yaml) ([#32](https://github.com/GCheung55/HullGuard/issues/32)).

### Changed
- Updated package metadata `name` in `pyproject.toml` to `HullGuard` and updated `HullGuardCapability.get_name()` to `"HullGuard - Post Processor"` for clearer display in OrcaSlicer's Slicing Pipeline Plugin selector.
- Decoupled [`.github/workflows/release.yml`](.github/workflows/release.yml) to publish Draft GitHub Releases so GitHub-only pre-releases can skip OrcaCloud distribution ([#21](https://github.com/GCheung55/HullGuard/issues/21)).
- Added Python `3.14` to the CI test matrix and upgraded GitHub Actions workflows to Node 24 runtimes ([#35](https://github.com/GCheung55/HullGuard/issues/35)).
- Modernized packaging with single-source dynamic versioning in [`src/hullguard/_version.py`](src/hullguard/_version.py), `importlib.resources` template loading in [`src/hullguard/config_ui.py`](src/hullguard/config_ui.py), PEP 735 `[dependency-groups]`, and Trove `classifiers` in `pyproject.toml` ([#33](https://github.com/GCheung55/HullGuard/issues/33)).
- Enabled `--strict-markers --strict-config` in `pyproject.toml` pytest settings ([#34](https://github.com/GCheung55/HullGuard/issues/34)).
- Enhanced [`scripts/dev.py`](scripts/dev.py) with worktree `PYTHONPATH`/`.venv` auto-detection, full `bump` syncing (`_version.py`, `README.md`, `SECURITY.md`, `uv.lock`), `verify-wheel`, and `check-docs` ([#31](https://github.com/GCheung55/HullGuard/issues/31)).

## [0.0.4] - 2026-12-14

### Added
- Read-only `--inspect` mode (and optional `--3mf` archive inspection) in [`hullguard.inspector`](src/hullguard/inspector.py) and `hullguard.cli`.
- Cross-platform local development helper (`scripts/dev.py`) for `test`, `build`, and `bump`.
- Standalone Config UI browser preview launcher (`scripts/preview_config_ui.py`, [#4](https://github.com/GCheung55/HullGuard/issues/4)).
- Cross-platform GitHub Actions CI (`ubuntu-latest`, `macos-latest`, `windows-latest` on Python 3.12 & 3.13) and release workflow.
- UTF-8 BOM handling for CLI `--config` JSON files.
- Pure-stdlib semantic config migration helper `migrate_config()` with `DEPRECATED_CONFIG_KEYS` and `config_validation_metadata()` ([#5](https://github.com/GCheung55/HullGuard/issues/5)).
- Offline custom HTML Config UI renderer (`hullguard.config_ui.render_config_ui()`) and self-contained [`src/hullguard/assets/config_ui.html`](src/hullguard/assets/config_ui.html) ([#6](https://github.com/GCheung55/HullGuard/issues/6)).
- Wired `has_config_ui()` and `get_config_ui()` into [`HullGuardCapability`](src/hullguard/orca_plugin.py), synced baseline specs, and verified bundled UI assets in the isolated `.whl` CI check ([#7](https://github.com/GCheung55/HullGuard/issues/7)).
- Playwright Chromium behavioral UI tests (`tests/test_config_ui_browser.py`), optional `ui` dev dependency group, and `ui-browser-tests` CI job ([#15](https://github.com/GCheung55/HullGuard/issues/15)).
- Repository documentation, GNU AGPL-3.0 `LICENSE`, Stitch Config UI visuals (`docs/images/`), issue/PR templates, and release workflow ([#16](https://github.com/GCheung55/HullGuard/issues/16)).
- HullGuard vector icon (`docs/images/hullguard-icon.svg`) and OrcaCloud raster PNG exports (`320x320` and `512x512`) across the README, Config UI, and Stitch screens ([#20](https://github.com/GCheung55/HullGuard/issues/20)).
- Uniform default-value badges (`default: <value>`) next to every field name in the custom Config UI ([#22](https://github.com/GCheung55/HullGuard/issues/22)).
- Real before/after 3DBenchy lower-hull comparison photos and print setup details in `README.md` ([#25](https://github.com/GCheung55/HullGuard/issues/25)).
- Release process runbook (`RELEASE.md`) linked from `README.md` and `CONTRIBUTING.md` ([#26](https://github.com/GCheung55/HullGuard/issues/26)).

### Changed
- Consolidated redundant `enable_flow_attenuation` into `enabled` (`HullGuardConfig` now has 13 active fields); `migrate_config()` folds `enable_flow_attenuation: false` into `enabled: false` before stripping deprecated keys ([#5](https://github.com/GCheung55/HullGuard/issues/5)).
- Updated `inspector.py` neutral-flow skip reason to `"Flow multiplier is 1.0 (no attenuation)"`.

### Removed
- Removed outer-wall Z-axis speed smoothing (`enable_speed_smoothing` and related parameters); pair HullGuard with [Smoothing Wall Speed Along Z](https://github.com/persano/smooth-z-wall-speed-plugin) instead.

### Fixed
- Synchronized `aria-checked` and visual switch track/thumb state immediately on click for all boolean switches in `config_ui.html` ([#11](https://github.com/GCheung55/HullGuard/issues/11)).
- Synchronized the `solid_flow_mult` text input directly to its companion range slider without snapping 3-decimal entries ([#12](https://github.com/GCheung55/HullGuard/issues/12)).
- Styled the `m82_resync_mode` `<select>` control consistently across light/dark WebViews with a custom SVG chevron and `base-select` enhancement.

## [0.0.3] - 2026-12-09

### Added
- Top-surface backing protection (`preserve_top_backing_layer`) to prevent under-extrusion gaps beneath visible top surfaces.
- Graduated linear flow decay (`enable_graduated_flow_decay`) across propagated transition layers.

## [0.0.2] - 2026-12-09

### Fixed
- Retained `;TYPE:` across non-type comments and wipes, matched `Internal bridge` capping layers, and added sparse-infill lookback support for OrcaSlicer `infill_combination`.
- Tuned default transition detection thresholds (`min_solid_e_mm = 15.0`, `solid_jump_ratio = 2.5`, `min_prev_sparse_e_mm = 0.5`).

## [0.0.1] - 2026-12-04

### Added
- Initial two-pass streaming G-code pipeline (`parser`, `analyzer`, `solver`, `rewriter`, atomic `pipeline`), standalone CLI (`hullguard.cli`), and OrcaSlicer `2.5.0-dev+` plugin adapter (`hullguard.orca_plugin`) packaged as a pure-Python `.whl`.
