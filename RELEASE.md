# Release Process

This runbook documents how to verify, version, build, tag, and publish a HullGuard release.

## Prerequisites

- Local `main` synced with `origin/main` and no uncommitted changes.
- Python `>= 3.12` and `uv` installed (or `.venv` set up per [CONTRIBUTING.md](CONTRIBUTING.md)).
- Node.js `>= 22` (with `npm`) installed and UI dependencies restored via `.venv/bin/python scripts/dev.py ui-install`.
- Passing [CI checks](.github/workflows/ci.yml) (`ui-build-and-test`, `test-and-build` across Linux, macOS, and Windows on Python 3.12/3.13/3.14, `ui-browser-tests`, and `lint-and-typecheck`).
- Push access to `GCheung55/HullGuard` (for branch pushes, PR merges, and `v*` tags).

## 1. Pre-Release Verification

Run the UI checks, test suite, lint and type checks, documentation link checks, and Playwright browser tests locally before cutting a release (`scripts/dev.py test` compiles `src/hullguard/assets/config_ui.html` via `ensure_ui_built()`; run `scripts/dev.py ui-build` first if invoking Playwright `pytest` standalone):

```bash
.venv/bin/python scripts/dev.py ui-check
.venv/bin/python scripts/dev.py test
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy src scripts tests hatch_build.py
.venv/bin/python scripts/dev.py check-docs
.venv/bin/python -m pytest -v tests/test_config_ui_browser.py
```

For releases that change UI layout or OrcaSlicer integration, run an optional manual smoke check:

- Preview the offline Config UI with `.venv/bin/python scripts/preview_config_ui.py` (supports `--config`, `--scope`, `--read-only`, `--has-preset-override`, `--theme`).
- Build and verify a local wheel with `.venv/bin/python scripts/dev.py build --verify` and confirm installation and execution in OrcaSlicer `2.5.0-dev+`.

## 2. Bump Version and Update Changelog

HullGuard uses [Semantic Versioning 2.0.0](https://semver.org/) (`MAJOR.MINOR.PATCH`) and tracks user-facing changes in [CHANGELOG.md](CHANGELOG.md).

1. Pick the next `X.Y.Z` version (`MAJOR` for breaking changes, `MINOR` for backward-compatible features, `PATCH` for bug fixes).
2. Update [`src/hullguard/_version.py`](src/hullguard/_version.py), the wheel install example in [README.md](README.md), the supported version table in [SECURITY.md](SECURITY.md), and `uv.lock` (pass `--no-lock` to skip `uv lock --offline`):

   ```bash
   .venv/bin/python scripts/dev.py bump X.Y.Z
   ```

3. Update [CHANGELOG.md](CHANGELOG.md): move entries from `## [Unreleased]` into a new `## [X.Y.Z] - YYYY-MM-DD` section and keep an empty `## [Unreleased]` section at the top.
4. Confirm any manual version references in [README.md](README.md) or release notes are accurate (historical notes such as `v0.0.1`–`v0.0.3` migration descriptions stay unchanged).
5. Re-run tests, lint/type checks, doc checks, and build + verify the wheel locally to catch packaging issues before tagging:

   ```bash
   .venv/bin/python scripts/dev.py ui-check
   .venv/bin/python scripts/dev.py test
   .venv/bin/ruff check .
   .venv/bin/ruff format --check .
   .venv/bin/mypy src scripts tests hatch_build.py
   .venv/bin/python scripts/dev.py check-docs
   .venv/bin/python scripts/dev.py build --verify
   ```

   (`scripts/dev.py build` runs offline by default; pass `--online` if build dependencies are not cached locally, or run `scripts/dev.py verify-wheel --write-sha256` to also generate `dist/SHA256SUMS.txt`.)

6. Commit the version bump and changelog changes via a PR or direct commit to `main`, and wait for [CI](.github/workflows/ci.yml) to turn green on `main`.

## 3. Tag and Create Draft GitHub Release

[`.github/workflows/release.yml`](.github/workflows/release.yml) (`Release Wheel`) runs automatically when you push an annotated tag matching `v*`. It builds and verifies the wheel, then creates a **Draft** GitHub Release (`--draft`) without publishing to OrcaCloud yet.

Create and push the release tag from the release commit on `main`:

```bash
git checkout main
git pull --ff-only origin main
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

The `Release Wheel` workflow performs these steps on `ubuntu-latest` with Python 3.12:

1. Verifies the pushed tag matches `v<version>` from [`src/hullguard/_version.py`](src/hullguard/_version.py) (fails immediately on mismatch).
2. Sets up Node.js 22 (caching `ui/package-lock.json`) and installs UI dependencies via `npm --prefix ui ci`.
3. Runs `uv run --no-sync python scripts/dev.py test` (which compiles `src/hullguard/assets/config_ui.html` via `ensure_ui_built()` and runs unit + CLI smoke tests).
4. Builds the universal wheel with `HULLGUARD_SKIP_UI_BUILD=1 uv build --wheel` (`dist/hullguard-X.Y.Z-py3-none-any.whl`), reusing the freshly compiled Config UI HTML.
5. Runs `uv run --no-sync python scripts/dev.py verify-wheel --write-sha256`, which installs the built wheel `--no-deps --offline` into a clean temporary virtual environment without `orca`, verifies `hullguard.__version__`, `'hullguard-schema' in hullguard.render_config_ui()`, and `python -m hullguard.cli --inspect tests/fixtures/benchy_klipper.gcode --json`, and writes `dist/SHA256SUMS.txt`.
6. Creates a **Draft** GitHub Release via `gh release create --draft` with the `.whl` file, `SHA256SUMS.txt`, and auto-generated release notes.

Monitor the workflow run in GitHub Actions until it finishes.

## 4. Publish Release and Verify OrcaCloud Distribution

After the draft GitHub Release is created:

1. Open the draft release on GitHub, review/edit the release notes, and confirm both `hullguard-X.Y.Z-py3-none-any.whl` and `SHA256SUMS.txt` are attached.
2. Verify the download checksum locally:

   ```bash
   # macOS / Linux
   shasum -a 256 -c SHA256SUMS.txt
   ```

   ```powershell
   # Windows PowerShell
   Get-FileHash .\hullguard-X.Y.Z-py3-none-any.whl -Algorithm SHA256
   ```

3. Choose how to publish:
   - **Publish to GitHub + OrcaCloud:** Click **Publish release** in GitHub. This triggers [`.github/workflows/publish-orcacloud.yml`](.github/workflows/publish-orcacloud.yml) (`on: release: types: [published]`), which requests a short-lived GitHub OIDC token (`audience=orcacloud`), downloads `hullguard-*-py3-none-any.whl`, and uploads it alongside [`docs/orca-cloud.md`](docs/orca-cloud.md) (`description` + `description_path`) and the release notes (`changelog`) to `vars.ORCACLOUD_RELEASE_WORKFLOW_URL`.
   - **Publish to GitHub only (skip OrcaCloud):** Check **Set as a pre-release** before clicking **Publish release** (`publish-orcacloud.yml` skips pre-releases via `!github.event.release.prerelease`).
4. For OrcaCloud releases, verify the `Publish to OrcaCloud` workflow log shows HTTP `201` (`{"status":"201","version":"X.Y.Z","level":...}` — full `response.json` is never printed), and confirm the updated version, changelog, and description appear cleanly on the **OrcaCloud Plugin Hub**.
5. Test installing or updating **HullGuard** directly from OrcaCloud inside OrcaSlicer `2.5.0-dev+` and confirm slicing and the Config UI open normally.

## 5. Rollback and Recovery

- **Tag pushed, draft created, issue found before clicking Publish release:** discard the draft release in GitHub, fix the issue on `main`, delete the tag locally and on `origin`, re-tag the fixed commit, and push again:

  ```bash
  git tag -d vX.Y.Z
  git push origin --delete vX.Y.Z
  ```

- **Tag pushed, workflow failed before creating the draft release:** fix the issue on `main`, delete the failed tag locally and on `origin`, re-tag the fixed commit, and push again.

- **Bug found after the GitHub Release is published:** do not delete or move a published `vX.Y.Z` tag, since users and caches may already reference it. Edit the GitHub Release notes to warn users if the release should not be used, fix the bug on `main`, and publish a new patch release (`X.Y.(Z+1)`).
