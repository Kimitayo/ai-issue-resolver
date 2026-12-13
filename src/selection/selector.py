
"""Orquestrador de descoberta e seleção de issues elegíveis.

Responsabilidades:
- Consultar issues abertas no GitHub.
- Aplicar filtros estruturais.
- Classificar issues usando o Gemini.
- Aplicar a política de elegibilidade.
- Resolver o commit da versão afetada.
- Disponibilizar todas as issues elegíveis.
- Permitir seleção manual ou determinística.

A descoberta é independente da escolha final.
"""

import re

from src.common.schemas import (
    IssueCase,
    IssueCandidate,
    IssueDiscoveryResult,
    Library,
    SelectionResult,
)

from src.common.selection import choose_issue

from src.selection.classifier import (
    IssueClassifier,
    IssueClassifierError,
)

from src.selection.github_client import (
    GitHubAPIError,
    GitHubClient,
)

from src.selection.policy import (
    IssueAssessment,
    assess_eligibility,
    precheck_issue,
)


VERSION_PATTERN = re.compile(
    r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$"
)

DEFAULT_MAX_ISSUES_TO_CLASSIFY = 50


class IssueSelector:
    """Coordena descoberta e seleção de issues."""

    def __init__(
        self,
        github_client: GitHubClient | None = None,
        classifier: IssueClassifier | None = None,
        max_issues_to_classify: int = DEFAULT_MAX_ISSUES_TO_CLASSIFY,
    ):
        if (
            not isinstance(max_issues_to_classify, int)
            or isinstance(max_issues_to_classify, bool)
            or max_issues_to_classify <= 0
        ):
            raise ValueError(
                "O limite de issues deve ser um inteiro positivo"
            )

        self.github_client = github_client or GitHubClient()

        self.classifier = classifier or IssueClassifier()

        self.max_issues_to_classify = max_issues_to_classify

    def _discovery_error(
        self,
        library: Library,
        message: str,
        total_open_issues: int = 0,
        structurally_valid_issues: int = 0,
        classified_issues: int = 0,
    ) -> IssueDiscoveryResult:
        """Cria um resultado de erro da descoberta."""

        return IssueDiscoveryResult(
            status="error",
            repository=library.repository,
            candidates=(),
            total_open_issues=total_open_issues,
            structurally_valid_issues=structurally_valid_issues,
            classified_issues=classified_issues,
            message=message,
        )

    def _resolve_commit_sha(
        self,
        library: Library,
        affected_ref: str,
    ) -> str:
        """Resolve uma referência Git para um SHA completo."""

        try:
            return self.github_client.get_commit_sha(
                library,
                affected_ref,
            )

        except GitHubAPIError as exc:

            if exc.status_code not in {404, 422}:
                raise

            # Algumas bibliotecas prefixam suas tags com v.
            if (
                VERSION_PATTERN.fullmatch(affected_ref)
                and not affected_ref.startswith("v")
            ):
                return self.github_client.get_commit_sha(
                    library,
                    f"v{affected_ref}",
                )

            raise

    def discover_eligible_issues(
        self,
        library: Library,
    ) -> IssueDiscoveryResult:
        """Descobre todas as issues elegíveis dentro do limite configurado."""

        # ETAPA 1 — Consulta das issues abertas.
        try:
            issues = self.github_client.list_open_issues(
                library
            )

        except (GitHubAPIError, ValueError) as exc:
            return self._discovery_error(
                library,
                f"Falha ao consultar issues do GitHub: {exc}",
            )

        # ETAPA 2 — Filtro estrutural.
        candidates = [
            issue
            for issue in issues
            if precheck_issue(issue).should_classify
        ]

        structurally_valid_count = len(candidates)

        # Limita as chamadas ao modelo.
        candidates = candidates[
            :self.max_issues_to_classify
        ]

        eligible_issues: list[IssueCandidate] = []

        classified_count = 0

        # ETAPA 3 — Classificação semântica.
        for issue in candidates:

            try:
                assessment: IssueAssessment = self.classifier.classify(
                    issue,
                    library,
                )

                classified_count += 1

            except IssueClassifierError as exc:
                return self._discovery_error(
                    library,
                    (
                        f"Falha na classificação da issue "
                        f"#{issue['number']}: {exc}"
                    ),
                    total_open_issues=len(issues),
                    structurally_valid_issues=structurally_valid_count,
                    classified_issues=classified_count,
                )

            # ETAPA 4 — Política determinística de elegibilidade.
            decision = assess_eligibility(
                issue,
                assessment,
            )

            if not decision.eligible:
                continue

            if not decision.affected_ref:
                continue

            # ETAPA 5 — Resolução do commit da versão afetada.
            try:
                base_commit = self._resolve_commit_sha(
                    library,
                    decision.affected_ref,
                )

            except GitHubAPIError as exc:

                # Referência inexistente: issue não elegível.
                if exc.status_code in {404, 422}:
                    continue

                return self._discovery_error(
                    library,
                    (
                        f"Falha ao resolver o commit da issue "
                        f"#{issue['number']}: {exc}"
                    ),
                    total_open_issues=len(issues),
                    structurally_valid_issues=structurally_valid_count,
                    classified_issues=classified_count,
                )

            except ValueError as exc:
                return self._discovery_error(
                    library,
                    (
                        f"Referência inválida na issue "
                        f"#{issue['number']}: {exc}"
                    ),
                    total_open_issues=len(issues),
                    structurally_valid_issues=structurally_valid_count,
                    classified_issues=classified_count,
                )

            # ETAPA 6 — Construção da candidata.
            labels = tuple(
                label.get("name", "")
                for label in issue.get("labels", [])
                if isinstance(label, dict)
                and label.get("name")
            )

            eligible_issues.append(
                IssueCandidate(
                    issue_number=issue["number"],
                    title=issue["title"],
                    description=issue["body"],
                    labels=labels,
                    html_url=issue.get("html_url"),
                    category=assessment.category,
                    complexity=assessment.complexity,
                    expected_behavior_clear=(
                        assessment.expected_behavior_clear
                    ),
                    reproduction_steps_clear=(
                        assessment.reproduction_steps_clear
                    ),
                    localized_scope=(
                        assessment.localized_scope
                    ),
                    linux_docker_pytest_compatible=(
                        assessment.linux_docker_pytest_compatible
                    ),
                    requires_external_service=(
                        assessment.requires_external_service
                    ),
                    requires_hardware=(
                        assessment.requires_hardware
                    ),
                    requires_secrets=(
                        assessment.requires_secrets
                    ),
                    requires_network_during_tests=(
                        assessment.requires_network_during_tests
                    ),
                    affected_ref=decision.affected_ref,
                    affected_ref_evidence=(
                        assessment.affected_ref_evidence
                    ),
                    base_commit=base_commit,
                    selection_reason=decision.reason,
                )
            )

        # ETAPA 7 — Ordenação das candidatas.
        eligible_issues.sort(
            key=lambda item: item.issue_number
        )

        # ETAPA 8 — Nenhuma issue elegível.
        if not eligible_issues:
            return IssueDiscoveryResult(
                status="no_eligible_issue",
                repository=library.repository,
                candidates=(),
                total_open_issues=len(issues),
                structurally_valid_issues=structurally_valid_count,
                classified_issues=classified_count,
                message=(
                    f"Nenhuma issue elegível foi encontrada em "
                    f"{library.repository}. "
                    f"{classified_count} issues foram classificadas."
                ),
            )

        # ETAPA 9 — Entrega de todas as candidatas.
        return IssueDiscoveryResult(
            status="completed",
            repository=library.repository,
            candidates=tuple(eligible_issues),
            total_open_issues=len(issues),
            structurally_valid_issues=structurally_valid_count,
            classified_issues=classified_count,
            message=(
                f"{len(eligible_issues)} issues elegíveis encontradas "
                f"em {library.repository}."
            ),
        )

    def _build_selection_result(
        self,
        library: Library,
        discovery: IssueDiscoveryResult,
        candidate: IssueCandidate,
        seed: int,
        selection_method: str,
    ) -> SelectionResult:
        """Transforma uma candidata em um caso congelável."""

        eligible_ids = tuple(
            item.issue_number
            for item in discovery.candidates
        )

        case = IssueCase(
            case_id=(
                f"{library.repository.replace('/', '-')}"
                f"-issue-{candidate.issue_number}"
            ),
            repository=library.repository,
            issue_number=candidate.issue_number,
            title=candidate.title,
            description=candidate.description,
            base_commit=candidate.base_commit,
            python_version=library.python_version,
            seed=seed,
            selection_reason=candidate.selection_reason,
        )

        return SelectionResult(
            status="selected",
            seed=seed,
            eligible_issue_numbers=eligible_ids,
            case=case,
            selection_method=selection_method,
            message=(
                f"Issue #{candidate.issue_number} selecionada "
                f"entre {len(eligible_ids)} candidatas elegíveis."
            ),
        )

    def select_candidate(
        self,
        library: Library,
        discovery: IssueDiscoveryResult,
        issue_number: int,
        seed: int,
    ) -> SelectionResult:
        """Registra a escolha manual de uma issue elegível."""

        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError(
                "A seed deve ser um número inteiro"
            )

        if not isinstance(issue_number, int) or isinstance(issue_number, bool):
            raise ValueError(
                "O número da issue deve ser um inteiro"
            )

        if discovery.repository != library.repository:
            raise ValueError(
                "A descoberta pertence a outro repositório"
            )

        if discovery.status != "completed":
            raise ValueError(
                "Não existe uma descoberta concluída para selecionar"
            )

        candidate = next(
            (
                item
                for item in discovery.candidates
                if item.issue_number == issue_number
            ),
            None,
        )

        if candidate is None:
            raise ValueError(
                f"A issue #{issue_number} não está entre as elegíveis"
            )

        return self._build_selection_result(
            library=library,
            discovery=discovery,
            candidate=candidate,
            seed=seed,
            selection_method="manual",
        )

    def select(
        self,
        library: Library,
        seed: int,
    ) -> SelectionResult:
        """Mantém a seleção determinística original."""

        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError(
                "A seed deve ser um número inteiro"
            )

        discovery = self.discover_eligible_issues(
            library
        )

        if discovery.status == "error":
            return SelectionResult(
                status="error",
                seed=seed,
                message=discovery.message,
            )

        if discovery.status == "no_eligible_issue":
            return SelectionResult(
                status="no_eligible_issue",
                seed=seed,
                message=discovery.message,
            )

        # Preserva o comportamento determinístico anterior.
        selected_number = choose_issue(
            [
                candidate.issue_number
                for candidate in discovery.candidates
            ],
            seed,
        )

        selected_candidate = next(
            candidate
            for candidate in discovery.candidates
            if candidate.issue_number == selected_number
        )

        return self._build_selection_result(
            library=library,
            discovery=discovery,
            candidate=selected_candidate,
            seed=seed,
            selection_method="deterministic",
        )
