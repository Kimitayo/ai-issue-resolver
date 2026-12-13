
"""Testes da política determinística de elegibilidade de issues"""

import pytest

from src.selection.policy import (
    IssueAssessment,
    assess_eligibility,
    precheck_issue,
)


@pytest.fixture
def issue():
    """Issue fictícia utilizada nos testes da política"""

    return {
        "number": 123,
        "state": "open",
        "title": "Empty input raises ZeroDivisionError",
        "body": (
            "Calling the function with an empty list raises an error\n"
            "Affected version: v2.32.0"
        ),
        "labels": [
            {"name": "bug"},
        ],
    }


@pytest.fixture
def assessment():
    """Classificação válida para uma issue simples"""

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
        affected_ref="v2.32.0",
        affected_ref_evidence="Affected version: v2.32.0",
        rationale="Bug simples com comportamento esperado verificável",
    )


def test_precheck_accepts_open_issue(issue):
    """Aceita issue aberta com descrição válida"""

    result = precheck_issue(issue)

    assert result.should_classify


def test_precheck_rejects_pull_request(issue):
    """Rejeita pull requests"""

    issue["pull_request"] = {"url": "example"}

    result = precheck_issue(issue)

    assert not result.should_classify


def test_precheck_rejects_closed_issue(issue):
    """Rejeita issues fechadas"""

    issue["state"] = "closed"

    result = precheck_issue(issue)

    assert not result.should_classify


@pytest.mark.parametrize(
    "field,value",
    [
        ("number", None),
        ("title", ""),
        ("body", ""),
    ],
)
def test_precheck_rejects_invalid_issue_fields(issue, field, value):
    """Rejeita issues sem campos obrigatórios"""

    issue[field] = value

    result = precheck_issue(issue)

    assert not result.should_classify


def test_accepts_valid_bug(issue, assessment):
    """Aceita bug simples, reproduzível e localizado"""

    result = assess_eligibility(issue, assessment)

    assert result.eligible
    assert result.affected_ref == "v2.32.0"


def test_labels_do_not_determine_eligibility(issue, assessment):
    """Verifica que labels não substituem a análise semântica"""

    issue["labels"] = [
        {"name": "enhancement"},
    ]

    result = assess_eligibility(issue, assessment)

    assert result.eligible


@pytest.mark.parametrize(
    "field,value",
    [
        ("category", "feature"),
        ("category", "documentation"),
        ("category", "question"),
        ("category", "duplicate"),
        ("category", "security"),
        ("complexity", "medium"),
        ("complexity", "high"),
        ("complexity", "unknown"),
        ("expected_behavior_clear", False),
        ("reproduction_steps_clear", False),
        ("localized_scope", False),
        ("linux_docker_pytest_compatible", False),
        ("requires_external_service", True),
        ("requires_hardware", True),
        ("requires_secrets", True),
        ("requires_network_during_tests", True),
    ],
)
def test_rejects_ineligible_assessment(issue, assessment, field, value):
    """Rejeita issues que não atendem aos critérios do experimento"""

    data = assessment.model_dump()
    data[field] = value

    invalid_assessment = IssueAssessment(**data)

    result = assess_eligibility(issue, invalid_assessment)

    assert not result.eligible


def test_rejects_missing_affected_ref(issue, assessment):
    """Rejeita issues sem versão afetada identificável"""

    data = assessment.model_dump()
    data["affected_ref"] = None
    data["affected_ref_evidence"] = None

    invalid_assessment = IssueAssessment(**data)

    result = assess_eligibility(issue, invalid_assessment)

    assert not result.eligible


def test_rejects_unsupported_affected_ref_evidence(issue, assessment):
    """Rejeita referências sem evidência na descrição original"""

    data = assessment.model_dump()
    data["affected_ref"] = "v9.99.0"
    data["affected_ref_evidence"] = "Affected version: v9.99.0"

    invalid_assessment = IssueAssessment(**data)

    result = assess_eligibility(issue, invalid_assessment)

    assert not result.eligible


def test_rejects_mutable_ref(issue, assessment):
    """Rejeita referências móveis como main e latest"""

    data = assessment.model_dump()
    data["affected_ref"] = "main"
    data["affected_ref_evidence"] = "Affected version: main"

    issue["body"] += "\nAffected version: main"

    invalid_assessment = IssueAssessment(**data)

    result = assess_eligibility(issue, invalid_assessment)

    assert not result.eligible
