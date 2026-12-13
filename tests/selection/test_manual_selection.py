
"""Testes da descoberta e seleção manual de issues."""

import pytest

from src.common.selection import choose_issue
from src.selection.catalog import REQUESTS_LIBRARY
from src.selection.policy import IssueAssessment
from src.selection.selector import IssueSelector
from src.selection.github_client import GitHubAPIError


SHA = "a" * 40


def make_issue(number, ref="v2.34.2"):
    return {
        "number": number,
        "state": "open",
        "title": f"Bug de teste {number}",
        "body": (
            f"Reprodução do problema.\n"
            f"Affected version: {ref}"
        ),
        "labels": [
            {"name": "bug"},
        ],
        "html_url": (
            f"https://github.com/psf/requests/issues/{number}"
        ),
    }


def make_assessment(ref="v2.34.2"):
    return IssueAssessment(
        category="bug",
        complexity="low",
        expected_behavior_clear=True,
        reproduction_steps_clear=True,
        localized_scope=True,
        linux_docker_pytest_compatible=True,
        requires_external_service=False,
        requires_hardware=False,
        requires_secrets=False,
        requires_network_during_tests=False,
        affected_ref=ref,
        affected_ref_evidence=f"Affected version: {ref}",
        rationale="Bug simples e reproduzível.",
    )


class FakeGitHubClient:

    def __init__(self, issues):
        self.issues = issues

    def list_open_issues(self, library):
        return self.issues

    def get_commit_sha(self, library, ref):
        if ref in {"v2.34.2", "2.34.2"}:
            return SHA

        raise GitHubAPIError(
            "Referência inexistente",
            status_code=404,
        )


class FakeClassifier:

    def __init__(self):
        self.calls = []

    def classify(self, issue, library):
        self.calls.append(issue["number"])
        return make_assessment()


def build_selector(issues):

    github = FakeGitHubClient(issues)
    classifier = FakeClassifier()

    selector = IssueSelector(
        github_client=github,
        classifier=classifier,
    )

    return selector, classifier


def test_discovery_returns_all_eligible_issues():

    issues = [
        make_issue(10),
        make_issue(20),
        make_issue(30),
    ]

    selector, classifier = build_selector(issues)

    result = selector.discover_eligible_issues(
        REQUESTS_LIBRARY
    )

    assert result.status == "completed"

    assert len(result.candidates) == 3

    assert [
        item.issue_number
        for item in result.candidates
    ] == [10, 20, 30]

    assert result.total_open_issues == 3
    assert result.structurally_valid_issues == 3
    assert result.classified_issues == 3

    assert len(classifier.calls) == 3


def test_discovery_preserves_issue_details():

    selector, _ = build_selector([
        make_issue(10),
    ])

    result = selector.discover_eligible_issues(
        REQUESTS_LIBRARY
    )

    candidate = result.candidates[0]

    assert candidate.issue_number == 10
    assert candidate.title == "Bug de teste 10"
    assert candidate.category == "bug"
    assert candidate.complexity == "low"
    assert candidate.affected_ref == "v2.34.2"
    assert candidate.base_commit == SHA
    assert candidate.html_url.endswith("/10")


def test_manual_selection_uses_user_choice():

    selector, _ = build_selector([
        make_issue(10),
        make_issue(20),
        make_issue(30),
    ])

    discovery = selector.discover_eligible_issues(
        REQUESTS_LIBRARY
    )

    seed = 42

    manual_issue = 10

    deterministic_issue = choose_issue(
        [10, 20, 30],
        seed,
    )

    assert manual_issue != deterministic_issue

    result = selector.select_candidate(
        library=REQUESTS_LIBRARY,
        discovery=discovery,
        issue_number=manual_issue,
        seed=seed,
    )

    assert result.status == "selected"

    assert result.selection_method == "manual"

    assert result.case.issue_number == manual_issue

    assert result.eligible_issue_numbers == (
        10,
        20,
        30,
    )


def test_manual_selection_rejects_unknown_issue():

    selector, _ = build_selector([
        make_issue(10),
        make_issue(20),
    ])

    discovery = selector.discover_eligible_issues(
        REQUESTS_LIBRARY
    )

    with pytest.raises(
        ValueError,
        match="não está entre as elegíveis",
    ):
        selector.select_candidate(
            library=REQUESTS_LIBRARY,
            discovery=discovery,
            issue_number=999,
            seed=42,
        )


def test_manual_selection_rejects_invalid_discovery():

    selector, _ = build_selector([
        make_issue(10),
    ])

    discovery = selector.discover_eligible_issues(
        REQUESTS_LIBRARY
    )

    with pytest.raises(ValueError):
        selector.select_candidate(
            library=REQUESTS_LIBRARY,
            discovery=discovery,
            issue_number=10,
            seed="42",
        )


def test_manual_selection_rejects_other_repository():

    from src.common.schemas import Library

    selector, _ = build_selector([
        make_issue(10),
    ])

    discovery = selector.discover_eligible_issues(
        REQUESTS_LIBRARY
    )

    other_library = Library(
        repository="other/project",
        python_version="3.12",
    )

    with pytest.raises(
        ValueError,
        match="outro repositório",
    ):
        selector.select_candidate(
            library=other_library,
            discovery=discovery,
            issue_number=10,
            seed=42,
        )
