"""Validation checks for OrcaCloud release metadata and publishing workflows."""

from __future__ import annotations

import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
ORCA_CLOUD_DOC = REPO_ROOT / "docs" / "orca-cloud.md"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"
ORCACLOUD_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish-orcacloud.yml"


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


def test_release_workflow_creates_draft_github_release_only() -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    assert "gh release create" in workflow
    assert "--draft" in workflow
    assert "audience=orcacloud" not in workflow
    assert "id-token: write" not in workflow


def test_publish_orcacloud_workflow_configures_safe_oidc_publish() -> None:
    workflow = ORCACLOUD_WORKFLOW.read_text(encoding="utf-8")
    for required_fragment in (
        "types: [published]",
        "!github.event.release.prerelease",
        "ORCACLOUD_RELEASE_WORKFLOW_URL",
        "id-token: write",
        "audience=orcacloud",
        "docs/orca-cloud.md",
        '--form-string "metadata=$metadata"',
        '(.release.body // "")[0:4000]',
        "'{status: $status, version, level: .security.level}'",
    ):
        assert required_fragment in workflow, (
            f"Missing {required_fragment!r} in publish-orcacloud.yml"
        )

    assert '-F "metadata=$metadata"' not in workflow
    assert "cat response.json" not in workflow
