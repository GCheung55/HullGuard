# Contributing to HullGuard

Thank you for helping improve HullGuard. This guide covers local development setup, test and preview commands, and the architectural rules enforced across the repository.

## Development Setup

Requirements:

- Python `>= 3.12`
- Node.js `>= 22` (with `npm`) for building and testing the Config UI
- [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`

```bash
git clone https://github.com/GCheung55/HullGuard.git
cd HullGuard
uv sync --group dev
.venv/bin/python scripts/dev.py ui-install
```

## Common Workflows

Run the full test suite and CLI idempotency smoke test (`ensure_ui_built()` compiles `src/hullguard/assets/config_ui.html` automatically when needed):

```bash
.venv/bin/python scripts/dev.py test
```

Work on the Config UI under [`ui/`](ui/) (see [`docs/designs/visual/DESIGN.md`](docs/designs/visual/DESIGN.md) and [`ui/src/styles/globals.css`](ui/src/styles/globals.css)):

```bash
.venv/bin/python scripts/dev.py ui-install   # Install locked UI dependencies (npm --prefix ui ci)
.venv/bin/python scripts/dev.py ui-dev       # Watch mode (vite build --watch)
.venv/bin/python scripts/dev.py ui-build     # Compile src/hullguard/assets/config_ui.html
.venv/bin/python scripts/dev.py ui-test      # Run Vitest unit tests (ui/src/lib/)
.venv/bin/python scripts/dev.py ui-lint      # Run Biome lint/format checks and tsc --noEmit
.venv/bin/python scripts/dev.py ui-check     # Run lint, typecheck, Vitest, and single-file build
```

Run tests locally with branch code coverage reported per file (run `.venv/bin/python scripts/dev.py ui-build` first on a fresh clone or after editing `ui/`, since standalone `pytest` does not call `ensure_ui_built()`):

```bash
.venv/bin/python scripts/dev.py ui-build
.venv/bin/python -m pytest --cov=hullguard --cov-report=term-missing
```

Run Ruff linting, formatting checks, and mypy static type checking:

```bash
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy src scripts tests hatch_build.py
```

Optionally install the [`pre-commit`](https://pre-commit.com/) hooks defined in [`.pre-commit-config.yaml`](.pre-commit-config.yaml) to auto-check and format staged changes on commit:

```bash
pre-commit install
```

Run the optional Playwright Chromium behavioral UI tests (install Chromium once if needed; ensure `src/hullguard/assets/config_ui.html` is compiled first with `scripts/dev.py ui-build`):

```bash
uv sync --group dev --group ui
uv run --no-sync playwright install chromium
.venv/bin/python scripts/dev.py ui-build
uv run --no-sync python -m pytest -v tests/test_config_ui_browser.py
```

Run the read-only inspector on the test fixture (works via `python -m hullguard` or `python -m hullguard.cli`):

```bash
.venv/bin/python -m hullguard --inspect tests/fixtures/benchy_klipper.gcode
```

Build and verify the pure-Python wheel into `dist/` (pass `--verify` to test-install the wheel offline without `orca`, or run `scripts/dev.py verify-wheel` separately):

```bash
.venv/bin/python scripts/dev.py build --verify
.venv/bin/python scripts/dev.py verify-wheel
```

Validate relative documentation links, image assets, and `docs/orca-cloud.md` constraints:

```bash
.venv/bin/python scripts/dev.py check-docs
```

Bump the package semver across `src/hullguard/_version.py`, `README.md`, `SECURITY.md`, and `uv.lock` (pass `--no-lock` to skip `uv lock --offline`):

```bash
.venv/bin/python scripts/dev.py bump 0.0.4
```

For the full build, tagging, and publishing runbook, see [RELEASE.md](RELEASE.md).

Preview the offline custom HTML Config UI locally in your browser (supports `--config`, `--scope`, `--read-only`, `--has-preset-override`, `--theme`):

```bash
python3 scripts/preview_config_ui.py --config '{"solid_flow_mult": 0.85, "propagate_layers": 1}' --theme dark
```

## Architecture & Coding Rules

1. **Keep core modules free of `orca` imports:**
   Only [`src/hullguard/orca_plugin.py`](src/hullguard/orca_plugin.py) may import `orca`. All other modules (`_version.py`, `__main__.py`, `models.py`, `config.py`, `parser.py`, `analyzer.py`, `solver.py`, `rewriter.py`, `pipeline.py`, `inspector.py`, `config_ui.py`, `cli.py`) must import only the Python standard library and run cleanly in headless test and CLI environments without OrcaSlicer installed.
2. **Zero runtime dependencies:**
   `[project].dependencies` in [`pyproject.toml`](pyproject.toml) must remain empty so the distributed `.whl` installs offline inside OrcaSlicer without external packages.
3. **Zero external assets in the Config UI:**
   `src/hullguard/assets/config_ui.html` (gitignored; compiled from [`ui/`](ui/)) executes in an opaque-origin desktop WebView. Never introduce `http://`, `https://`, protocol-relative URLs, `localStorage`, `window.confirm()`, or unsafe `innerHTML` interpolation of config values. Design tokens live in [`ui/src/styles/globals.css`](ui/src/styles/globals.css); visual and WebView invariants live in [`docs/designs/visual/DESIGN.md`](docs/designs/visual/DESIGN.md).
4. **Preserve G-code safety invariants:**
   Never touch extrusion before the first layer change or inside thumbnails, preserve line endings (`\n` vs `\r\n`), flush local `G92` resyncs before feature/layer/mode boundaries in `M82` `local_g92` mode, and keep output processing idempotent via `; HULLGUARD_APPLIED`.

## Pull Request Process

1. Create a feature branch or worktree from up-to-date `main`.
2. Add or update unit tests in [`tests/`](tests/) alongside code changes.
3. Confirm `.venv/bin/python scripts/dev.py ui-check` (when modifying `ui/`), `.venv/bin/python scripts/dev.py test`, `.venv/bin/python scripts/dev.py check-docs`, `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, and `.venv/bin/mypy src scripts tests hatch_build.py` pass with zero failures (or open a draft PR if you want early feedback while iterating).
4. Reference the related GitHub issue (`Closes #<number>`) in the PR description.
5. Check that GitHub Actions (`ui-build-and-test`, `test-and-build` across `ubuntu-latest`, `macos-latest`, `windows-latest` on Python `3.12`/`3.13`/`3.14`, `ui-browser-tests`, and `lint-and-typecheck`) passes cleanly.

All contributions are licensed under GNU `AGPL-3.0-or-later` (see [LICENSE](LICENSE)).
