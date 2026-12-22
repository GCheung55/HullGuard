## Summary

- What does this PR change and why?
- Related issue: Closes #

## Verification

- [ ] `.venv/bin/python scripts/dev.py test` passes locally (`pytest` + `--verify-idempotent` smoke test)
- [ ] New or updated unit tests cover the change
- [ ] Core modules (everything except `src/hullguard/orca_plugin.py`) import cleanly without `orca`
- [ ] `[project].dependencies` in `pyproject.toml` remains empty (no new runtime dependencies)
- [ ] If modifying `ui/`, no external URLs, `localStorage`, `window.confirm()`, `fetch`, `XMLHttpRequest`, or `sendBeacon` were introduced (`scripts/dev.py ui-check` passes)
