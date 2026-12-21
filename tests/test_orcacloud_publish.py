"""Validation checks for OrcaCloud release metadata and publishing workflows."""

from __future__ import annotations

import re

from tests._helpers import REPO_ROOT

ORCA_CLOUD_DOC = REPO_ROOT / "docs" / "orca-cloud.md"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"
ORCACLOUD_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish-orcacloud.yml"
SETUP_PYTHON_ENV_ACTION = REPO_ROOT / ".github" / "actions" / "setup-python-env" / "action.yml"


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


def test_workflows_use_shared_setup_python_env_action() -> None:
    assert SETUP_PYTHON_ENV_ACTION.is_file(), (
        "Missing shared composite action .github/actions/setup-python-env/action.yml"
    )
    action = SETUP_PYTHON_ENV_ACTION.read_text(encoding="utf-8")
    for required_fragment in (
        "using: composite",
        "python-version:",
        'default: "3.12"',
        "sync-args:",
        'default: "--group dev"',
        "uses: astral-sh/setup-uv@v10.4.2",
        "enable-cache: true",
        "uv python install",
        "uv sync",
    ):
        assert required_fragment in action, (
            f"Missing {required_fragment!r} in .github/actions/setup-python-env/action.yml"
        )

    run_count = len(re.findall(r"(?m)^\s+run:", action))
    bash_shell_count = len(re.findall(r"(?m)^\s+shell:\s+bash\s*$", action))
    assert run_count >= 2
    assert bash_shell_count == run_count, (
        "Every run step in setup-python-env/action.yml must declare shell: bash"
    )

    ci_workflow = CI_WORKFLOW.read_text(encoding="utf-8")
    release_workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    assert "astral-sh/setup-uv" not in ci_workflow
    assert "astral-sh/setup-uv" not in release_workflow
    assert ci_workflow.count("uses: ./.github/actions/setup-python-env") == 3
    assert release_workflow.count("uses: ./.github/actions/setup-python-env") == 1
