
"""Contratos compartilhados do AI Issue Resolver.

Define os modelos utilizados pelas arquiteturas, pelo seletor de issues,
pela avaliação e pelos ambientes de execução.
"""

from typing import Literal
from hashlib import sha256
import json

from pydantic import BaseModel, ConfigDict, Field, model_validator


Architecture = Literal[
    "workflow",
    "single_agent",
    "multi_agent",
]


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )


class Library(Contract):
    repository: str
    python_version: str

    test_command: tuple[str, ...] = (
        "python",
        "-m",
        "pytest",
        "-q",
    )


class IssueCase(Contract):
    """Issue efetivamente escolhida para o experimento."""

    case_id: str
    repository: str
    issue_number: int = Field(gt=0)
    title: str
    description: str
    base_commit: str = Field(
        pattern=r"^[0-9a-f]{40}$"
    )
    python_version: str
    seed: int
    selection_reason: str


class IssueCandidate(Contract):
    """Issue que passou pelos critérios de elegibilidade."""

    issue_number: int = Field(gt=0)

    title: str
    description: str

    labels: tuple[str, ...] = ()

    html_url: str | None = None

    category: Literal[
        "bug",
        "regression",
    ]

    complexity: Literal["low"]

    expected_behavior_clear: bool
    reproduction_steps_clear: bool
    localized_scope: bool
    linux_docker_pytest_compatible: bool

    requires_external_service: bool
    requires_hardware: bool
    requires_secrets: bool
    requires_network_during_tests: bool

    affected_ref: str
    affected_ref_evidence: str

    base_commit: str = Field(
        pattern=r"^[0-9a-f]{40}$"
    )

    selection_reason: str


class IssueDiscoveryResult(Contract):
    """Resultado da descoberta de issues elegíveis."""

    status: Literal[
        "completed",
        "no_eligible_issue",
        "error",
    ]

    repository: str

    candidates: tuple[IssueCandidate, ...] = ()

    total_open_issues: int = Field(ge=0)

    structurally_valid_issues: int = Field(ge=0)

    classified_issues: int = Field(ge=0)

    message: str

    @model_validator(mode="after")
    def validate_discovery(self):
        numbers = tuple(
            candidate.issue_number
            for candidate in self.candidates
        )

        if numbers != tuple(sorted(set(numbers))):
            raise ValueError(
                "As issues candidatas devem ser únicas e ordenadas"
            )

        if self.structurally_valid_issues > self.total_open_issues:
            raise ValueError(
                "Quantidade de issues estruturalmente válidas inválida"
            )

        if self.classified_issues > self.structurally_valid_issues:
            raise ValueError(
                "Quantidade de issues classificadas inválida"
            )

        if self.status == "completed" and not self.candidates:
            raise ValueError(
                "Descoberta concluída exige candidatas"
            )

        if self.status != "completed" and self.candidates:
            raise ValueError(
                "Descoberta sem sucesso não pode apresentar candidatas"
            )

        if not self.message.strip():
            raise ValueError(
                "A descoberta precisa apresentar uma mensagem"
            )

        return self


class SelectionResult(Contract):
    """Resultado da escolha de uma issue para o experimento."""

    status: Literal[
        "selected",
        "no_eligible_issue",
        "error",
    ]

    seed: int

    eligible_issue_numbers: tuple[int, ...] = ()

    case: IssueCase | None = None

    selection_method: Literal[
        "deterministic",
        "manual",
    ] = "deterministic"

    message: str = ""

    @model_validator(mode="after")
    def validate_selection(self):
        from .selection import choose_issue

        ids = self.eligible_issue_numbers

        if ids != tuple(sorted(set(ids))) or any(i <= 0 for i in ids):
            raise ValueError(
                "IDs devem ser positivos, únicos e ordenados"
            )

        if self.status == "selected":

            if not self.case or not ids or self.case.seed != self.seed:
                raise ValueError(
                    "Seleção exige caso, candidatos e seed correspondente"
                )

            if self.case.issue_number not in ids:
                raise ValueError(
                    "A issue escolhida precisa estar entre as elegíveis"
                )

            # A seleção determinística continua respeitando a seed.
            # Na seleção manual, a escolha é feita pelo usuário.
            if (
                self.selection_method == "deterministic"
                and self.case.issue_number != choose_issue(ids, self.seed)
            ):
                raise ValueError(
                    "Issue incompatível com a seleção determinística"
                )

        elif self.case is not None or not self.message:
            raise ValueError(
                "Falha exige mensagem e não pode conter caso"
            )

        if self.status == "no_eligible_issue" and ids:
            raise ValueError(
                "Lista de elegíveis deve estar vazia"
            )

        return self


class Environment(Contract):
    workspace_id: str
    case_id: str

    architecture: Architecture | Literal["evaluation"]


class Budget(Contract):
    max_attempts: int = Field(default=3, gt=0)
    max_tool_calls: int = Field(default=30, gt=0)
    max_seconds: int = Field(default=600, gt=0)
    max_tokens: int = Field(default=200000, gt=0)


class ToolResult(Contract):
    ok: bool

    output: str = ""
    error: str = ""

    exit_code: int | None = None


class Metrics(Contract):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)

    latency_seconds: float = Field(ge=0)

    cost_usd: float | None = Field(default=None, ge=0)

    tool_calls: int = Field(ge=0)


class ResolutionResult(Contract):
    case_id: str

    architecture: Architecture

    diagnosis: str
    patch: str

    modified_files: tuple[str, ...] = ()

    attempts: int = Field(ge=0)

    status: Literal[
        "candidate",
        "failed",
        "budget_exceeded",
    ]

    metrics: Metrics


class PrivateTestFile(Contract):
    path: str = Field(min_length=1)
    content: str = Field(min_length=1)


class PrivateTestBundle(Contract):
    """Artefato privado; somente o avaliador e seu executor podem recebê-lo."""

    case_id: str

    files: tuple[PrivateTestFile, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_paths(self):
        paths = [f.path for f in self.files]

        if len(set(paths)) != len(paths):
            raise ValueError("Arquivos duplicados")

        for path in paths:
            if (
                any(part in ("", ".", "..") for part in path.split("/"))
                or "\\" in path
                or ":" in path
                or not path.endswith(".py")
            ):
                raise ValueError(
                    "Caminho de teste privado inválido"
                )

        return self

    def digest(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )

        return sha256(payload.encode("utf-8")).hexdigest()


class Rubric(Contract):
    criterion_id: str

    description: str

    weight: int = Field(gt=0, le=100)

    acceptance: str

    verification: Literal[
        "test",
        "judge",
    ]

    mandatory: bool


class RubricSet(Contract):
    case_id: str

    rubric_id: str

    criteria: tuple[Rubric, ...] = Field(min_length=1)

    private_test_bundle_id: str

    private_test_sha256: str = Field(
        pattern=r"^[0-9a-f]{64}$"
    )

    @model_validator(mode="after")
    def validate_criteria(self):

        if sum(c.weight for c in self.criteria) != 100:
            raise ValueError(
                "Pesos devem somar 100"
            )

        if len({
            c.criterion_id
            for c in self.criteria
        }) != len(self.criteria):
            raise ValueError(
                "IDs de critérios duplicados"
            )

        if not any(
            c.mandatory and c.verification == "test"
            for c in self.criteria
        ):
            raise ValueError(
                "Exigir ao menos um teste obrigatório"
            )

        return self


class CriterionResult(Contract):
    criterion_id: str

    score: float = Field(ge=0, le=1)

    evidence: str


class EvaluationResult(Contract):
    case_id: str

    architecture: Architecture

    rubric_id: str

    criteria: tuple[CriterionResult, ...]

    score: float = Field(ge=0, le=100)

    status: Literal[
        "passed",
        "failed",
        "invalid_evaluation",
    ]

    reproduction_passed: bool

    no_new_regressions: bool

    security_passed: bool

    metrics: Metrics

    @model_validator(mode="after")
    def validate_gates(self):

        if self.status == "passed" and not all((
            self.reproduction_passed,
            self.no_new_regressions,
            self.security_passed,
        )):
            raise ValueError(
                "Aprovação exige todos os gates obrigatórios"
            )

        return self
