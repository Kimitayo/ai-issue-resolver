
"""Orquestrador de seleção determinística de issues elegíveis"""

import re

from src.common.schemas import IssueCase, Library, SelectionResult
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
    """Seleciona uma issue real e reproduzível para o experimento"""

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

    def _error(
        self,
        seed: int,
        message: str,
    ) -> SelectionResult:
        """Cria um resultado de erro sem inventar candidatos"""

        return SelectionResult(
            status="error",
            seed=seed,
            message=message,
        )

    def _resolve_commit_sha(
        self,
        library: Library,
        affected_ref: str,
    ) -> str:
        """Resolve a referência afetada, considerando tags com prefixo v"""

        try:
            return self.github_client.get_commit_sha(
                library,
                affected_ref,
            )

        except GitHubAPIError as exc:
            if exc.status_code not in {404, 422}:
                raise

            # Algumas bibliotecas prefixam suas tags de versão com v
            if (
                VERSION_PATTERN.fullmatch(affected_ref)
                and not affected_ref.startswith("v")
            ):
                return self.github_client.get_commit_sha(
                    library,
                    f"v{affected_ref}",
                )

            raise

    def select(
        self,
        library: Library,
        seed: int,
    ) -> SelectionResult:
        """Consulta, classifica e seleciona uma issue de forma determinística"""

        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError("A seed deve ser um número inteiro")

        # Etapa 1 — Consulta das issues abertas
        try:
            issues = self.github_client.list_open_issues(library)

        except (GitHubAPIError, ValueError) as exc:
            return self._error(
                seed,
                f"Falha ao consultar issues do GitHub: {exc}",
            )

        # Etapa 2 — Filtro estrutural
        candidates = [
            issue
            for issue in issues
            if precheck_issue(issue).should_classify
        ]

        # Limita as chamadas ao modelo às issues mais recentes
        candidates = candidates[:self.max_issues_to_classify]

        eligible_cases = {}

        # Etapa 3 — Classificação semântica e política
        for issue in candidates:

            try:
                assessment: IssueAssessment = self.classifier.classify(
                    issue,
                    library,
                )

            except IssueClassifierError as exc:
                return self._error(
                    seed,
                    f"Falha na classificação da issue "
                    f"#{issue['number']}: {exc}",
                )

            decision = assess_eligibility(
                issue,
                assessment,
            )

            if not decision.eligible:
                continue

            # Etapa 4 — Resolução do commit exato
            try:
                base_commit = self._resolve_commit_sha(
                    library,
                    decision.affected_ref,
                )

            except GitHubAPIError as exc:

                # Referência inexistente significa que não podemos
                # congelar a versão afetada dessa issue
                if exc.status_code in {404, 422}:
                    continue

                return self._error(
                    seed,
                    f"Falha ao resolver o commit da issue "
                    f"#{issue['number']}: {exc}",
                )

            except ValueError as exc:
                return self._error(
                    seed,
                    f"Referência inválida na issue "
                    f"#{issue['number']}: {exc}",
                )

            eligible_cases[issue["number"]] = {
                "issue": issue,
                "assessment": assessment,
                "base_commit": base_commit,
                "reason": decision.reason,
            }

        # Etapa 5 — Verificação de candidatos elegíveis
        eligible_ids = tuple(sorted(eligible_cases))

        if not eligible_ids:
            return SelectionResult(
                status="no_eligible_issue",
                seed=seed,
                eligible_issue_numbers=(),
                message=(
                    f"Nenhuma issue elegível foi encontrada entre "
                    f"{len(candidates)} issues analisadas do repositório "
                    f"{library.repository}"
                ),
            )

        # Etapa 6 — Seleção determinística com a seed recebida
        selected_number = choose_issue(
            eligible_ids,
            seed,
        )

        selected = eligible_cases[selected_number]
        issue = selected["issue"]

        # Etapa 7 — Congelamento do caso selecionado
        case = IssueCase(
            case_id=(
                f"{library.repository.replace('/', '-')}"
                f"-issue-{selected_number}"
            ),
            repository=library.repository,
            issue_number=selected_number,
            title=issue["title"],
            description=issue["body"],
            base_commit=selected["base_commit"],
            python_version=library.python_version,
            seed=seed,
            selection_reason=selected["reason"],
        )

        # Etapa 8 — Resultado conforme contrato compartilhado
        return SelectionResult(
            status="selected",
            seed=seed,
            eligible_issue_numbers=eligible_ids,
            case=case,
            message=(
                f"Issue #{selected_number} selecionada entre "
                f"{len(eligible_ids)} candidatas elegíveis"
            ),
        )
