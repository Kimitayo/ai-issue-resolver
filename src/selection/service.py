
"""
Serviço de aplicação para descoberta e seleção manual de issues.

Responsabilidades:
- Disponibilizar as bibliotecas cadastradas.
- Executar a descoberta de issues elegíveis.
- Registrar métricas da descoberta.
- Receber a escolha manual do usuário.
- Congelar o IssueCase selecionado.
- Salvar snapshot e métricas da seleção.

A interface deve chamar este serviço, sem acessar diretamente
o GitHubClient, o Gemini ou o IssueSelector.
"""

import time

from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from src.common.config import DEFAULT_SEED
from src.common.config import get_llm_identifier
from src.common.llm import create_llm
from src.common.schemas import (
    IssueDiscoveryResult,
    Library,
    SelectionResult,
)

from src.selection import (
    GitHubClient,
    IssueClassifier,
    IssueSelector,
    get_library,
    list_libraries,
)

from src.selection.metrics import (
    SelectionMetrics,
    build_selection_metrics,
    save_selection_metrics,
)

from src.selection.snapshot import (
    DEFAULT_SNAPSHOT_DIR,
    save_selection_snapshot,
)


# Seleções realizadas pela interface ficam separadas
# dos snapshots determinísticos utilizados nos experimentos.
DEFAULT_UI_SELECTION_DIR = (
    DEFAULT_SNAPSHOT_DIR / "manual"
)


@dataclass(frozen=True)
class DiscoverySession:
    """Dados de uma descoberta aguardando escolha do usuário."""

    library: Library
    discovery: IssueDiscoveryResult

    seed: int

    model: str

    latency_seconds: float

    input_tokens: int | None
    output_tokens: int | None

    model_calls: int

    metrics_path: Path | None = None


@dataclass(frozen=True)
class SelectionCompletion:
    """Resultado da seleção manual e dos arquivos persistidos."""

    selection: SelectionResult

    metrics: SelectionMetrics

    snapshot_path: Path

    metrics_path: Path


class IssueSelectionService:
    """Coordena o processo de descoberta e seleção manual."""

    def __init__(
        self,
        selector: IssueSelector,
        model_name: str,
        output_dir: str | Path = DEFAULT_UI_SELECTION_DIR,
    ):
        self.selector = selector
        self.model_name = model_name
        self.output_dir = Path(output_dir)

    @classmethod
    def from_environment(
        cls,
        output_dir: str | Path = DEFAULT_UI_SELECTION_DIR,
        max_issues_to_classify: int = 50,
    ):
        """Inicializa os componentes reais a partir do ambiente."""

        load_dotenv()

        model_name = get_llm_identifier()

        llm = create_llm()

        github_client = GitHubClient()

        classifier = IssueClassifier(
            llm=llm,
        )

        selector = IssueSelector(
            github_client=github_client,
            classifier=classifier,
            max_issues_to_classify=max_issues_to_classify,
        )

        return cls(
            selector=selector,
            model_name=model_name,
            output_dir=output_dir,
        )

    def get_available_libraries(self) -> tuple[Library, ...]:
        """Retorna as bibliotecas disponíveis no catálogo."""

        return list_libraries()

    @staticmethod
    def _validate_seed(seed: int) -> None:
        """Valida a seed utilizada no experimento."""

        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError(
                "A seed deve ser um número inteiro."
            )

    @staticmethod
    def _read_meter(classifier):
        """Obtém os valores atuais do medidor do modelo."""

        meter = getattr(classifier, "meter", None)

        if meter is None:
            return None, None, 0

        input_tokens, output_tokens = meter.token_usage()

        return (
            input_tokens,
            output_tokens,
            meter.model_calls,
        )

    @staticmethod
    def _usage_difference(before, after):
        """Calcula o consumo de tokens desta descoberta."""

        if after is None:
            return None

        if before is None:
            return after

        return max(0, after - before)

    def _build_metrics(
        self,
        session: DiscoverySession,
        selection: SelectionResult,
    ) -> SelectionMetrics:
        """Constrói as métricas da execução."""

        selected_number = (
            selection.case.issue_number
            if selection.case is not None
            else None
        )

        return build_selection_metrics(
            repository=session.library.repository,
            seed=session.seed,
            selection_status=selection.status,
            selected_issue_number=selected_number,
            model=session.model,
            latency_seconds=session.latency_seconds,
            input_tokens=session.input_tokens,
            output_tokens=session.output_tokens,
            model_calls=session.model_calls,
            selection_message=selection.message,
        )

    def discover_issues(
        self,
        library_name: str,
        seed: int = DEFAULT_SEED,
    ) -> DiscoverySession:
        """
        Descobre as issues elegíveis de uma biblioteca.

        Esta etapa NÃO escolhe automaticamente uma issue.
        Retorna todas as candidatas para o usuário decidir.
        """

        self._validate_seed(seed)

        library = get_library(library_name)

        # Captura o uso do modelo antes da descoberta.
        before_input, before_output, before_calls = (
            self._read_meter(self.selector.classifier)
        )

        start = time.perf_counter()

        discovery = self.selector.discover_eligible_issues(
            library
        )

        elapsed = time.perf_counter() - start

        # Captura o uso após a classificação.
        after_input, after_output, after_calls = (
            self._read_meter(self.selector.classifier)
        )

        input_tokens = self._usage_difference(
            before_input,
            after_input,
        )

        output_tokens = self._usage_difference(
            before_output,
            after_output,
        )

        model_calls = max(
            0,
            after_calls - before_calls,
        )

        session = DiscoverySession(
            library=library,
            discovery=discovery,
            seed=seed,
            model=self.model_name,
            latency_seconds=elapsed,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model_calls=model_calls,
        )

        # Quando não existem candidatas ou ocorreu erro,
        # registra as métricas sem criar um snapshot inválido.
        if discovery.status != "completed":

            failed_selection = SelectionResult(
                status=discovery.status,
                seed=seed,
                message=discovery.message,
            )

            metrics = self._build_metrics(
                session,
                failed_selection,
            )

            metrics_path = save_selection_metrics(
                metrics,
                self.output_dir,
            )

            session = DiscoverySession(
                library=session.library,
                discovery=session.discovery,
                seed=session.seed,
                model=session.model,
                latency_seconds=session.latency_seconds,
                input_tokens=session.input_tokens,
                output_tokens=session.output_tokens,
                model_calls=session.model_calls,
                metrics_path=metrics_path,
            )

        return session

    def select_issue(
        self,
        session: DiscoverySession,
        issue_number: int,
    ) -> SelectionCompletion:
        """
        Recebe a escolha do usuário e congela o caso.

        Somente issues presentes na descoberta concluída
        podem ser selecionadas.
        """

        if not isinstance(session, DiscoverySession):
            raise TypeError(
                "Sessão de descoberta inválida."
            )

        if session.discovery.status != "completed":
            raise ValueError(
                "Não existe uma descoberta concluída."
            )

        # Executa a seleção manual.
        selection = self.selector.select_candidate(
            library=session.library,
            discovery=session.discovery,
            issue_number=issue_number,
            seed=session.seed,
        )

        # Constrói as métricas da execução.
        metrics = self._build_metrics(
            session,
            selection,
        )

        # Congela o caso escolhido.
        snapshot_path = save_selection_snapshot(
            library=session.library,
            selection=selection,
            output_dir=self.output_dir,
        )

        # Persiste as métricas separadamente.
        metrics_path = save_selection_metrics(
            metrics,
            self.output_dir,
        )

        return SelectionCompletion(
            selection=selection,
            metrics=metrics,
            snapshot_path=snapshot_path,
            metrics_path=metrics_path,
        )
