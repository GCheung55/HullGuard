## Summary

- What does this PR change and why?
- Related issue: Closes #

## Verification

- [ ] `.venv/bin/python scripts/dev.py test` passes locally (`pytest` + `--verify-idempotent` smoke test)
- [ ] New or updated unit tests cover the change
- [ ] Core modules (everything except `src/hullguard/orca_plugin.py`) import cleanly without `orca`
- [ ] `[project].dependencies` in `pyproject.toml` remains empty (no new runtime dependencies)
- [ ] If modifying `src/hullguard/assets/config_ui.html`, no external URLs, `localStorage`, or `window.confirm()` were introduced
