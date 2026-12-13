
"""Testes do orquestrador de seleção de issues"""

import pytest

from src.common.selection import choose_issue
from src.selection.catalog import REQUESTS_LIBRARY
from src.selection.classifier import IssueClassifierError
from src.selection.github_client import GitHubAPIError
from src.selection.policy import IssueAssessment
from src.selection.selector import IssueSelector


SHA = "a" * 40


def make_issue(number, ref="v2.34.2"):
    """Cria uma issue fictícia para os testes"""

    return {
        "number": number,
        "state": "open",
        "title": f"Bug de teste {number}",
        "body": (
            f"Reprodução do problema na função\n"
            f"Affected version: {ref}"
        ),
        "labels": [{"name": "bug"}],
    }


def make_assessment(ref="v2.34.2", category="bug"):
    """Cria uma avaliação semântica estruturada"""

    return IssueAssessment(
        category=category,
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
        rationale="Bug simples, localizado e reproduzível",
    )


class FakeGitHubClient:
    """Simula as consultas ao GitHub"""

    def __init__(
        self,
        issues=None,
        sha_by_ref=None,
        list_error=None,
        ref_errors=None,
    ):
        self.issues = issues or []
        self.sha_by_ref = sha_by_ref or {}
        self.list_error = list_error
        self.ref_errors = ref_errors or {}
        self.requested_refs = []

    def list_open_issues(self, library):
        if self.list_error:
            raise self.list_error

        return self.issues

    def get_commit_sha(self, library, ref):
        self.requested_refs.append(ref)

        if ref in self.sha_by_ref:
            return self.sha_by_ref[ref]

        if ref in self.ref_errors:
            raise self.ref_errors[ref]

        raise GitHubAPIError(
            f"Referência inexistente: {ref}",
            status_code=404,
        )


class FakeClassifier:
    """Simula a classificação semântica"""

    def __init__(self, assessments=None, error=None):
        self.assessments = assessments or {}
        self.error = error
        self.calls = []

    def classify(self, issue, library):
        self.calls.append(issue["number"])

        if self.error:
            raise self.error

        return self.assessments[issue["number"]]


@pytest.fixture
def valid_issues():
    return [
        make_issue(10),
        make_issue(20),
        make_issue(30),
    ]


@pytest.fixture
def valid_assessments(valid_issues):
    return {
        issue["number"]: make_assessment()
        for issue in valid_issues
    }



"""Monta o seletor com dependências simuladas"""

def build_selector(
    issues,
    assessments,
    sha_by_ref=None,
    **kwargs,
):
    """Monta o seletor com dependências simuladas"""

    # Usa o SHA padrão somente quando nenhum mapa foi informado
    if sha_by_ref is None:
        sha_by_ref = {"v2.34.2": SHA}

    github = FakeGitHubClient(
        issues=issues,
        sha_by_ref=sha_by_ref,
        list_error=kwargs.get("list_error"),
        ref_errors=kwargs.get("ref_errors"),
    )

    classifier = FakeClassifier(
        assessments=assessments,
        error=kwargs.get("classifier_error"),
    )

    selector = IssueSelector(
        github_client=github,
        classifier=classifier,
        max_issues_to_classify=kwargs.get("max_issues", 50),
    )

    return selector, github, classifier



def test_select_returns_selection_result(
    valid_issues,
    valid_assessments,
):
    """Verifica retorno conforme o contrato compartilhado"""

    selector, _, _ = build_selector(
        valid_issues,
        valid_assessments,
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "selected"
    assert result.case is not None
    assert result.seed == 42


def test_select_uses_deterministic_seed(
    valid_issues,
    valid_assessments,
):
    """Verifica se a seleção respeita a seed recebida"""

    selector, _, _ = build_selector(
        valid_issues,
        valid_assessments,
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    expected = choose_issue([10, 20, 30], 42)

    assert result.case.issue_number == expected
    assert result.eligible_issue_numbers == (10, 20, 30)


def test_select_freezes_issue_data(
    valid_issues,
    valid_assessments,
):
    """Verifica se o caso contém os dados congelados"""

    selector, _, _ = build_selector(
        valid_issues,
        valid_assessments,
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.case.repository == "psf/requests"
    assert result.case.base_commit == SHA
    assert result.case.python_version == "3.12"
    assert result.case.seed == 42
    assert result.case.title.startswith("Bug de teste")


def test_select_resolves_version_with_v_prefix():
    """Verifica resolução de versões com prefixo v"""

    issue = make_issue(10, ref="2.34.2")

    assessment = make_assessment(ref="2.34.2")

    selector, github, _ = build_selector(
        [issue],
        {10: assessment},
        sha_by_ref={"v2.34.2": SHA},
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "selected"
    assert github.requested_refs == ["2.34.2", "v2.34.2"]
    assert result.case.base_commit == SHA


def test_select_returns_no_eligible_issue():
    """Verifica resultado quando nenhuma issue é elegível"""

    issue = make_issue(10)

    assessment = make_assessment(category="feature")

    selector, _, _ = build_selector(
        [issue],
        {10: assessment},
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "no_eligible_issue"
    assert result.case is None
    assert result.eligible_issue_numbers == ()
    assert result.message


def test_select_handles_empty_issue_list():
    """Verifica resultado quando o GitHub não possui issues abertas"""

    selector, _, _ = build_selector([], {})

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "no_eligible_issue"
    assert result.case is None
    assert result.message


def test_select_distinguishes_github_api_error():
    """Verifica que falha da API não é confundida com lista vazia"""

    selector, _, _ = build_selector(
        [],
        {},
        list_error=GitHubAPIError(
            "Rate limit exceeded",
            status_code=403,
        ),
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "error"
    assert result.case is None
    assert "Rate limit" in result.message


def test_select_handles_classifier_error(valid_issues):
    """Verifica tratamento de falhas do classificador"""

    selector, _, _ = build_selector(
        valid_issues,
        {},
        classifier_error=IssueClassifierError(
            "Gemini indisponível"
        ),
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "error"
    assert "Gemini indisponível" in result.message



"""Verifica rejeição de issue sem commit resolvível"""

def test_select_rejects_unresolvable_commit():
    """Verifica rejeição de issue sem commit resolvível"""

    issue = make_issue(10)
    assessment = make_assessment()

    selector, _, _ = build_selector(
        [issue],
        {10: assessment},
        sha_by_ref={},
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "no_eligible_issue"
    assert result.case is None




"""Verifica erro da API durante a resolução do commit"""

def test_select_handles_commit_api_error():
    """Verifica erro da API durante a resolução do commit"""

    issue = make_issue(10)
    assessment = make_assessment()

    selector, _, _ = build_selector(
        [issue],
        {10: assessment},
        sha_by_ref={},
        ref_errors={
            "v2.34.2": GitHubAPIError(
                "Rate limit exceeded",
                status_code=403,
            )
        },
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "error"
    assert "commit" in result.message.lower()



def test_select_respects_classification_limit(
    valid_issues,
    valid_assessments,
):
    """Verifica o limite de chamadas ao classificador"""

    selector, _, classifier = build_selector(
        valid_issues,
        valid_assessments,
        max_issues=2,
    )

    result = selector.select(REQUESTS_LIBRARY, seed=42)

    assert result.status == "selected"
    assert len(classifier.calls) == 2
    assert result.eligible_issue_numbers == (10, 20)


def test_select_rejects_invalid_seed(
    valid_issues,
    valid_assessments,
):
    """Verifica validação da seed"""

    selector, _, _ = build_selector(
        valid_issues,
        valid_assessments,
    )

    with pytest.raises(ValueError):
        selector.select(REQUESTS_LIBRARY, seed="42")
