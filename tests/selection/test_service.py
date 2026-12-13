
"""Testes do serviço de descoberta e seleção manual."""

import pytest

from src.common.schemas import Library
from src.selection.policy import IssueAssessment
from src.selection.selector import IssueSelector
from src.selection.service import IssueSelectionService
from src.selection.snapshot import load_selection_snapshot


SHA = "a" * 40


class FakeMeter:

    def __init__(self):
        self.model_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def token_usage(self):
        return (
            self.input_tokens,
            self.output_tokens,
        )


class FakeGitHub:

    def __init__(self, issues):
        self.issues = issues

    def list_open_issues(self, library):
        return self.issues

    def get_commit_sha(self, library, ref):
        return SHA


class FakeClassifier:

    def __init__(self, category="bug"):
        self.category = category
        self.meter = FakeMeter()

    def classify(self, issue, library):

        self.meter.model_calls += 1
        self.meter.input_tokens += 100
        self.meter.output_tokens += 50

        return IssueAssessment(
            category=self.category,
            complexity="low",
            expected_behavior_clear=True,
            reproduction_steps_clear=True,
            localized_scope=True,
            linux_docker_pytest_compatible=True,
            requires_external_service=False,
            requires_hardware=False,
            requires_secrets=False,
            requires_network_during_tests=False,
            affected_ref="v2.34.2",
            affected_ref_evidence="Affected version: v2.34.2",
            rationale="Problema simples e localizado.",
        )


def make_issue(number):

    return {
        "number": number,
        "state": "open",
        "title": f"Bug de teste {number}",
        "body": (
            "Descrição do problema.\n"
            "Affected version: v2.34.2"
        ),
        "labels": [
            {"name": "bug"},
        ],
        "html_url": (
            f"https://github.com/psf/requests/issues/{number}"
        ),
    }


def build_service(
    tmp_path,
    category="bug",
):

    library = Library(
        repository="psf/requests",
        python_version="3.12",
        test_command=(
            "python",
            "-m",
            "pytest",
            "-q",
            "tests",
        ),
    )

    github = FakeGitHub([
        make_issue(10),
        make_issue(20),
        make_issue(30),
    ])

    classifier = FakeClassifier(
        category=category,
    )

    selector = IssueSelector(
        github_client=github,
        classifier=classifier,
    )

    service = IssueSelectionService(
        selector=selector,
        model_name="modelo-teste",
        output_dir=tmp_path,
    )

    return service


def test_service_lists_available_libraries(tmp_path):

    service = build_service(tmp_path)

    libraries = service.get_available_libraries()

    assert len(libraries) == 1
    assert libraries[0].repository == "psf/requests"


def test_service_discovers_eligible_issues(tmp_path):

    service = build_service(tmp_path)

    session = service.discover_issues(
        library_name="requests",
        seed=42,
    )

    assert session.discovery.status == "completed"

    assert len(session.discovery.candidates) == 3

    assert [
        item.issue_number
        for item in session.discovery.candidates
    ] == [10, 20, 30]

    assert session.model == "modelo-teste"

    assert session.model_calls == 3

    assert session.input_tokens == 300

    assert session.output_tokens == 150


def test_service_manually_selects_issue_and_saves_snapshot(
    tmp_path,
):

    service = build_service(tmp_path)

    session = service.discover_issues(
        "requests",
        seed=42,
    )

    result = service.select_issue(
        session=session,
        issue_number=10,
    )

    assert result.selection.status == "selected"

    assert result.selection.selection_method == "manual"

    assert result.selection.case.issue_number == 10

    assert result.selection.case.repository == "psf/requests"

    assert result.snapshot_path.exists()

    assert result.metrics_path.exists()

    snapshot = load_selection_snapshot(
        result.snapshot_path
    )

    assert snapshot.selection.case.issue_number == 10

    assert snapshot.selection.selection_method == "manual"


def test_service_rejects_issue_not_in_discovery(tmp_path):

    service = build_service(tmp_path)

    session = service.discover_issues("requests")

    with pytest.raises(
        ValueError,
        match="não está entre as elegíveis",
    ):

        service.select_issue(
            session=session,
            issue_number=999,
        )


def test_service_rejects_invalid_seed(tmp_path):

    service = build_service(tmp_path)

    with pytest.raises(ValueError):

        service.discover_issues(
            "requests",
            seed="42",
        )


def test_service_records_no_eligible_issues(tmp_path):

    service = build_service(
        tmp_path,
        category="feature",
    )

    session = service.discover_issues("requests")

    assert session.discovery.status == "no_eligible_issue"

    assert session.discovery.candidates == ()

    assert session.metrics_path is not None

    assert session.metrics_path.exists()


def test_service_rejects_unknown_library(tmp_path):

    service = build_service(tmp_path)

    with pytest.raises(
        ValueError,
        match="não cadastrada",
    ):

        service.discover_issues(
            "biblioteca-inexistente"
        )
