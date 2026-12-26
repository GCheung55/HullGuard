"""Validation checks for OrcaCloud release metadata and publishing workflows."""

from __future__ import annotations

import re

from tests._helpers import REPO_ROOT, load_script_module

ORCA_CLOUD_DOC = REPO_ROOT / "docs" / "orca-cloud.md"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
DEPENDABOT_CONFIG = REPO_ROOT / ".github" / "dependabot.yml"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"
ORCACLOUD_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish-orcacloud.yml"
SETUP_PYTHON_ENV_ACTION = REPO_ROOT / ".github" / "actions" / "setup-python-env" / "action.yml"


def test_orca_cloud_description_meets_platform_constraints() -> None:
    dev = load_script_module("hullguard_dev_script", "scripts/dev.py")
    dev.check_docs(repo_root=REPO_ROOT)

    text = ORCA_CLOUD_DOC.read_text(encoding="utf-8")
    assert "https://github.com/persano/smooth-z-wall-speed-plugin" in text
    assert re.search(r"!\[[^\]]*\]\(([^)]+)\)", text), (
        "Expected at least one screenshot/photo in docs/orca-cloud.md"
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
        "hullguard-${version}-py3-none-any.whl",
        "SHA256SUMS.txt",
        "sha256sum -c",
    ):
        assert required_fragment in workflow, (
            f"Missing {required_fragment!r} in publish-orcacloud.yml"
        )

    assert "hullguard-*-py3-none-any.whl" not in workflow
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
        "enable-cache: true",
        "uv python install",
        "uv sync --locked",
        "PYTHON_VERSION: ${{ inputs.python-version }}",
        "SYNC_ARGS: ${{ inputs.sync-args }}",
    ):
        assert required_fragment in action, (
            f"Missing {required_fragment!r} in .github/actions/setup-python-env/action.yml"
        )
    assert re.search(r"(?m)^\s+uses:\s+astral-sh/setup-uv@[0-9a-f]{40}\s+#\s+v\S+\s*$", action), (
        "setup-python-env/action.yml must pin astral-sh/setup-uv to a 40-char commit SHA "
        "with an inline version comment"
    )

    run_blocks: list[str] = []
    in_run = False
    run_indent = 0
    for line in action.splitlines():
        run_match = re.match(r"^(\s*)run:\s*(.*)$", line)
        if run_match:
            run_indent = len(run_match.group(1))
            in_run = True
            if run_match.group(2):
                run_blocks.append(run_match.group(2))
            continue
        if in_run:
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip())
            if indent > run_indent:
                run_blocks.append(line)
            else:
                in_run = False
    for block_line in run_blocks:
        assert "${{ inputs." not in block_line, (
            "setup-python-env/action.yml must pass inputs via env:, not interpolate "
            f"directly in run: ({block_line!r})"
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


def test_github_actions_are_sha_pinned_and_workflows_scope_permissions() -> None:
    github_dir = REPO_ROOT / ".github"
    workflow_files = sorted((github_dir / "workflows").glob("*.yml"))
    action_files = sorted((github_dir / "actions").glob("**/*.yml"))
    assert workflow_files, "Expected at least one GitHub Actions workflow"

    uses_pattern = re.compile(r"^\s*-?\s*uses:\s*(.+?)\s*$")
    pinned_pattern = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}\s+#\s+v\S+$")

    for path in [*workflow_files, *action_files]:
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            match = uses_pattern.match(line)
            if not match:
                continue
            target = match.group(1)
            if target.startswith("./"):
                continue
            assert pinned_pattern.match(target), (
                f"{path.relative_to(REPO_ROOT)}:{lineno} must pin external action to a 40-char "
                f"commit SHA with an inline version comment, got {target!r}"
            )

    for workflow_path in workflow_files:
        text = workflow_path.read_text(encoding="utf-8")
        assert re.search(r"(?m)^\s*permissions:\s*$", text), (
            f"{workflow_path.relative_to(REPO_ROOT)} must declare an explicit permissions block"
        )

    ci_text = CI_WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r"(?m)^permissions:\n  contents: read\s*$", ci_text), (
        "ci.yml must declare top-level permissions: contents: read"
    )


def test_dependabot_declares_uv_ecosystem() -> None:
    assert DEPENDABOT_CONFIG.is_file(), "Missing .github/dependabot.yml"
    config = DEPENDABOT_CONFIG.read_text(encoding="utf-8")
    assert 'package-ecosystem: "uv"' in config


def test_ci_workflow_runs_mypy_across_tests() -> None:
    ci_text = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "uv run --no-sync mypy src scripts tests" in ci_text
