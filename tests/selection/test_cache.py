
"""Testes do cache persistente de classificações."""

from src.common.schemas import Library
from src.selection.cache import ClassificationCache
from src.selection.policy import IssueAssessment


SHA = "a" * 64


def make_issue():
    return {
        "number": 7658,
        "state": "open",
        "title": "Bug de teste",
        "body": "Affected version: 2.34.2",
        "labels": [{"name": "bug"}],
    }


def make_library():
    return Library(
        repository="psf/requests",
        python_version="3.12",
    )


def make_assessment():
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
        affected_ref="2.34.2",
        affected_ref_evidence="Affected version: 2.34.2",
        rationale="Bug simples e localizado.",
    )


def test_cache_returns_none_when_not_found(tmp_path):
    cache = ClassificationCache(tmp_path)

    result = cache.get(
        make_issue(),
        make_library(),
        "gemini-3.8-flash",
    )

    assert result is None


def test_cache_saves_and_recovers_assessment(tmp_path):
    cache = ClassificationCache(tmp_path)

    issue = make_issue()
    library = make_library()
    assessment = make_assessment()

    path = cache.set(
        issue,
        library,
        "gemini-3.8-flash",
        assessment,
    )

    assert path.exists()

    recovered = cache.get(
        issue,
        library,
        "gemini-3.8-flash",
    )

    assert recovered is not None
    assert recovered == assessment


def test_cache_invalidates_when_issue_changes(tmp_path):
    cache = ClassificationCache(tmp_path)

    issue = make_issue()
    library = make_library()

    cache.set(
        issue,
        library,
        "gemini-3.8-flash",
        make_assessment(),
    )

    issue["body"] = "Descrição completamente diferente"

    recovered = cache.get(
        issue,
        library,
        "gemini-3.8-flash",
    )

    assert recovered is None


def test_cache_separates_models(tmp_path):
    cache = ClassificationCache(tmp_path)

    issue = make_issue()
    library = make_library()

    cache.set(
        issue,
        library,
        "gemini-3.8-flash",
        make_assessment(),
    )

    recovered = cache.get(
        issue,
        library,
        "gemini-2.5-flash",
    )

    assert recovered is None


def test_cache_separates_repositories(tmp_path):
    cache = ClassificationCache(tmp_path)

    issue = make_issue()
    library = make_library()

    cache.set(
        issue,
        library,
        "gemini-3.8-flash",
        make_assessment(),
    )

    another_library = Library(
        repository="outro/projeto",
        python_version="3.12",
    )

    recovered = cache.get(
        issue,
        another_library,
        "gemini-3.8-flash",
    )

    assert recovered is None
