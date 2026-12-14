"""Validation checks for OrcaCloud release metadata and publishing workflow."""

from __future__ import annotations

import pathlib
import re


REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
ORCA_CLOUD_DOC = REPO_ROOT / "docs" / "orca-cloud.md"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"


def test_orca_cloud_description_meets_platform_constraints() -> None:
    text = ORCA_CLOUD_DOC.read_text(encoding="utf-8")
    assert 100 <= len(text) <= 10000
    assert "https://github.com/persano/smooth-z-wall-speed-plugin" in text

    image_matches = list(re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text))
    assert image_matches, "Expected at least one screenshot/photo in docs/orca-cloud.md"
    for match in image_matches:
        target = match.group(1)
        assert not target.startswith(("http://", "https://")), (
            f"Image path in docs/orca-cloud.md should be repo-relative, got {target!r}"
        )
        resolved = (ORCA_CLOUD_DOC.parent / target).resolve()
        assert resolved.is_file(), f"Missing image asset referenced by docs/orca-cloud.md: {target}"

    for match in re.finditer(r"(?<!!)\[[^\]]+\]\(([^)]+)\)", text):
        target = match.group(1)
        assert target.startswith("https://"), (
            f"Non-image link in docs/orca-cloud.md must be a full https:// URL, got {target!r}"
        )


def test_release_workflow_configures_safe_orcacloud_oidc_publish() -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    for required_fragment in (
        "publish-orcacloud:",
        "needs: build-and-release",
        "id-token: write",
        "audience=orcacloud",
        "ORCACLOUD_RELEASE_WORKFLOW_URL",
        "docs/orca-cloud.md",
        "'{status: $status, version, level: .security.level}'",
    ):
        assert required_fragment in workflow, f"Missing {required_fragment!r} in release.yml"

    assert "cat response.json" not in workflow
