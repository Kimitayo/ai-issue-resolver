
"""Política de elegibilidade de issues para o experimento"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


IssueCategory = Literal[
    "bug",
    "regression",
    "feature",
    "documentation",
    "question",
    "duplicate",
    "security",
    "other",
]

IssueComplexity = Literal[
    "low",
    "medium",
    "high",
    "unknown",
]


class IssueAssessment(BaseModel):
    """Resultado estruturado da análise semântica de uma issue"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    category: IssueCategory

    complexity: IssueComplexity

    expected_behavior_clear: bool

    reproduction_steps_clear: bool

    localized_scope: bool

    linux_docker_pytest_compatible: bool

    requires_external_service: bool

    requires_hardware: bool

    requires_secrets: bool

    requires_network_during_tests: bool

    affected_ref: str | None = None

    affected_ref_evidence: str | None = None

    rationale: str = Field(min_length=1, max_length=1500)


@dataclass(frozen=True)
class PrecheckDecision:
    """Resultado da validação estrutural da issue"""

    should_classify: bool
    reason: str


@dataclass(frozen=True)
class EligibilityDecision:
    """Resultado final da política de elegibilidade"""

    eligible: bool
    reason: str
    affected_ref: str | None = None


MUTABLE_REFS = {
    "main",
    "master",
    "head",
    "latest",
    "stable",
    "develop",
}


def precheck_issue(issue: Mapping) -> PrecheckDecision:
    """Executa filtros estruturais antes de chamar o LLM"""

    if not isinstance(issue, Mapping):
        return PrecheckDecision(
            False,
            "Issue inválida",
        )

    if issue.get("pull_request") is not None:
        return PrecheckDecision(
            False,
            "Pull requests não são elegíveis",
        )

    if str(issue.get("state", "")).lower() != "open":
        return PrecheckDecision(
            False,
            "A issue não está aberta",
        )

    number = issue.get("number")

    if (
        not isinstance(number, int)
        or isinstance(number, bool)
        or number <= 0
    ):
        return PrecheckDecision(
            False,
            "Número de issue inválido",
        )

    title = issue.get("title")
    body = issue.get("body")

    if not isinstance(title, str) or not title.strip():
        return PrecheckDecision(
            False,
            "A issue não possui título válido",
        )

    if not isinstance(body, str) or not body.strip():
        return PrecheckDecision(
            False,
            "A issue não possui descrição suficiente",
        )

    return PrecheckDecision(
        True,
        "Issue aprovada no filtro estrutural",
    )


def assess_eligibility(
    issue: Mapping,
    assessment: IssueAssessment,
) -> EligibilityDecision:
    """Aplica as regras determinísticas de elegibilidade"""

    precheck = precheck_issue(issue)

    if not precheck.should_classify:
        return EligibilityDecision(
            False,
            precheck.reason,
        )

    if assessment.category not in {"bug", "regression"}:
        return EligibilityDecision(
            False,
            "A issue não representa um bug ou regressão",
        )

    if assessment.complexity != "low":
        return EligibilityDecision(
            False,
            "A complexidade não é baixa",
        )

    required_conditions = {
        "expected_behavior_clear": assessment.expected_behavior_clear,
        "reproduction_steps_clear": assessment.reproduction_steps_clear,
        "localized_scope": assessment.localized_scope,
        "linux_docker_pytest_compatible": (
            assessment.linux_docker_pytest_compatible
        ),
    }

    for condition, satisfied in required_conditions.items():
        if not satisfied:
            return EligibilityDecision(
                False,
                f"Critério obrigatório não atendido: {condition}",
            )

    forbidden_dependencies = {
        "requires_external_service": assessment.requires_external_service,
        "requires_hardware": assessment.requires_hardware,
        "requires_secrets": assessment.requires_secrets,
        "requires_network_during_tests": (
            assessment.requires_network_during_tests
        ),
    }

    for dependency, required in forbidden_dependencies.items():
        if required:
            return EligibilityDecision(
                False,
                f"Dependência incompatível com o experimento: {dependency}",
            )

    affected_ref = (
        assessment.affected_ref.strip()
        if assessment.affected_ref
        else ""
    )

    evidence = (
        assessment.affected_ref_evidence.strip()
        if assessment.affected_ref_evidence
        else ""
    )

    if not affected_ref or not evidence:
        return EligibilityDecision(
            False,
            "Não foi possível identificar a versão afetada",
        )

    if affected_ref.lower() in MUTABLE_REFS:
        return EligibilityDecision(
            False,
            "A referência informada não identifica uma versão fixa",
        )

    issue_text = f"{issue['title']}\n{issue['body']}"

    if evidence not in issue_text:
        return EligibilityDecision(
            False,
            "A evidência da versão não aparece na descrição original",
        )

    if affected_ref.casefold() not in evidence.casefold():
        return EligibilityDecision(
            False,
            "A evidência não comprova a referência da versão afetada",
        )

    return EligibilityDecision(
        eligible=True,
        reason=assessment.rationale,
        affected_ref=affected_ref,
    )
