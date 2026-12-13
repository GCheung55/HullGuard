# Release Process

This runbook documents how to verify, version, build, tag, and publish a HullGuard release.

## Prerequisites

- Local `main` synced with `origin/main` and no uncommitted changes.
- Python `>= 3.12` and `uv` installed (or `.venv` set up per [CONTRIBUTING.md](CONTRIBUTING.md)).
- Passing [CI checks](.github/workflows/ci.yml) (`test-and-build` across Linux, macOS, and Windows on Python 3.12/3.13, plus `ui-browser-tests`).
- Push access to `GCheung55/HullGuard` (for branch pushes, PR merges, and `v*` tags).

## 1. Pre-Release Verification

Run the test suite and Playwright browser tests locally before cutting a release:

```bash
.venv/bin/python scripts/dev.py test
.venv/bin/python -m pytest -v tests/test_config_ui_browser.py
```

For releases that change UI layout or OrcaSlicer integration, run an optional manual smoke check:

- Preview the offline Config UI with `.venv/bin/python scripts/preview_config_ui.py` (supports `--config`, `--scope`, `--read-only`, `--has-preset-override`, `--theme`).
- Build a local wheel with `.venv/bin/python scripts/dev.py build` and verify installation and execution in OrcaSlicer `2.5.0-dev+`.

## 2. Bump Version and Update Changelog

HullGuard uses [Semantic Versioning 2.0.0](https://semver.org/) (`MAJOR.MINOR.PATCH`) and tracks user-facing changes in [CHANGELOG.md](CHANGELOG.md).

1. Pick the next `X.Y.Z` version (`MAJOR` for breaking changes, `MINOR` for backward-compatible features, `PATCH` for bug fixes).
2. Update [`pyproject.toml`](pyproject.toml) and [`src/hullguard/__init__.py`](src/hullguard/__init__.py) atomically:

   ```bash
   .venv/bin/python scripts/dev.py bump X.Y.Z
   ```

3. Update [CHANGELOG.md](CHANGELOG.md): move entries from `## [Unreleased]` into a new `## [X.Y.Z] - YYYY-MM-DD` section and keep an empty `## [Unreleased]` section at the top.
4. Update any version-specific examples in [README.md](README.md) (such as the wheel filename in the installation command) if needed.
5. Re-run tests and build the wheel locally to catch packaging issues before tagging:

   ```bash
   .venv/bin/python scripts/dev.py test
   .venv/bin/python scripts/dev.py build
   ```

   (`scripts/dev.py build` runs offline by default; pass `--online` if build dependencies are not cached locally.)

6. Commit the version bump and changelog changes via a PR or direct commit to `main`, and wait for [CI](.github/workflows/ci.yml) to turn green on `main`.

## 3. Tag and Publish to GitHub Releases

[`.github/workflows/release.yml`](.github/workflows/release.yml) (`Release Wheel`) runs automatically when you push an annotated tag matching `v*`.

Create and push the release tag from the release commit on `main`:

```bash
git checkout main
git pull --ff-only origin main
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

The `Release Wheel` workflow performs these steps on `ubuntu-latest` with Python 3.12:

1. Verifies the pushed tag matches `v<version>` from [`pyproject.toml`](pyproject.toml) (fails immediately on mismatch).
2. Runs `uv run --no-sync python scripts/dev.py test`.
3. Builds the universal wheel with `uv build --wheel` (`dist/hullguard-X.Y.Z-py3-none-any.whl`).
4. Installs the built wheel `--no-deps --offline` into a clean temporary virtual environment without `orca`, verifying `hullguard.__version__` and `'hullguard-schema' in hullguard.render_config_ui()`.
5. Generates `dist/SHA256SUMS.txt`.
6. Creates the GitHub Release via `gh release create` with the `.whl` file, `SHA256SUMS.txt`, and auto-generated release notes.

Monitor the workflow run in GitHub Actions until it succeeds.

## 4. Post-Release Verification and OrcaCloud Distribution

After the workflow finishes:

1. Check the GitHub Release page for `vX.Y.Z` and confirm both `hullguard-X.Y.Z-py3-none-any.whl` and `SHA256SUMS.txt` are attached.
2. Verify the download checksum locally:

   ```bash
   # macOS / Linux
   shasum -a 256 -c SHA256SUMS.txt
   ```

   ```powershell
   # Windows PowerShell
   Get-FileHash .\hullguard-X.Y.Z-py3-none-any.whl -Algorithm SHA256
   ```

3. Publish or update the release on the **OrcaCloud Plugin Hub**. Automated OIDC trusted publishing is tracked in [Issue #21](https://github.com/GCheung55/HullGuard/issues/21); until that lands, publish/update the OrcaCloud listing manually after the GitHub Release is live.

## 5. Rollback and Recovery

- **Tag pushed, workflow failed before publishing a GitHub Release:** fix the issue on `main`, delete the failed tag locally and on `origin`, re-tag the fixed commit, and push again:

  ```bash
  git tag -d vX.Y.Z
  git push origin --delete vX.Y.Z
  ```

- **Bug found after the GitHub Release is published:** do not delete or move a published `vX.Y.Z` tag, since users and caches may already reference it. Edit the GitHub Release notes to warn users if the release should not be used, fix the bug on `main`, and publish a new patch release (`X.Y.(Z+1)`).
