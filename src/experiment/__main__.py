
"""Executa o experimento com a issue e as métricas congeladas.

Utiliza o snapshot do Issue Selector e seu arquivo de métricas.
Executa Workflow, Single Agent e Multi-Agent sobre o mesmo caso,
em sandboxes isolados via SandboxEnvironmentManager (Docker por padrão).
"""

import argparse
import tempfile
from pathlib import Path

from dotenv import load_dotenv

from src.architectures.multi_agent.resolver import MultiAgentResolver
from src.architectures.single_agent import SingleAgentResolver
from src.architectures.workflow import WorkflowResolver
from src.common.config import DEFAULT_BUDGET
from src.common.config import get_llm_identifier
from src.common.llm import create_llm
from src.common.schemas import Budget, IssueCase
from src.environments.adapter import SandboxEnvironmentManager
from src.evaluation.agents import LLMJudge, LLMProposer
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.store import ArtifactStore
from src.experiment.runner import run_experiment
from src.selection.metrics import SelectionMetrics
from src.selection.snapshot import load_selection_snapshot


DEFAULT_SNAPSHOT = (
    Path("fixtures")
    / "selections"
    / "psf-requests-issue-7661-seed-42.json"
)

DEFAULT_SELECTION_METRICS = (
    Path("fixtures")
    / "selections"
    / "psf-requests-issue-7661-seed-42-metrics.json"
)


def load_selection_metrics(
    path: Path,
    case,
    model: str,
) -> SelectionMetrics:
    """Carrega e valida as métricas da seleção congelada."""

    if not path.exists():
        raise FileNotFoundError(
            f"Arquivo de métricas não encontrado: {path}"
        )

    metrics = SelectionMetrics.model_validate_json(
        path.read_text(encoding="utf-8")
    )

    if metrics.selection_status != "selected":
        raise ValueError(
            "As métricas não representam uma seleção concluída"
        )

    if metrics.repository != case.repository:
        raise ValueError(
            "O repositório das métricas difere do snapshot"
        )

    if metrics.selected_issue_number != case.issue_number:
        raise ValueError(
            "A issue das métricas difere do snapshot"
        )

    if metrics.seed != case.seed:
        raise ValueError(
            "A seed das métricas difere do snapshot"
        )

    if metrics.model != model:

        # Compatibilidade com métricas antigas, que registravam
        # somente o identificador do modelo, sem o provedor.
        provider, separator, model_name = model.partition("::")

        legacy_compatible = (
            separator == "::"
            and provider == "google"
            and metrics.model == model_name
        )

        if not legacy_compatible:
            raise ValueError(
                f"O modelo da seleção ({metrics.model}) "
                f"difere do modelo do experimento ({model}). "
                "Execute novamente a seleção com o provedor atual."
            )
    return metrics


def main() -> None:
    """Monta e executa o experimento completo."""

    parser = argparse.ArgumentParser(
        description="Executa o experimento de resolução de issues"
    )

    parser.add_argument(
        "--out",
        type=Path,
        default=Path("results"),
        help="Diretório para salvar os resultados",
    )

    parser.add_argument(
        "--snapshot",
        type=Path,
        default=DEFAULT_SNAPSHOT,
        help="Arquivo JSON da issue selecionada",
    )

    parser.add_argument(
        "--selection-metrics",
        type=Path,
        default=DEFAULT_SELECTION_METRICS,
        help="Arquivo JSON das métricas da seleção",
    )

    parser.add_argument(
        "--backend",
        choices=("docker", "local"),
        default="docker",
        help="Backend de isolamento do sandbox (padrão: docker)",
    )

    parser.add_argument(
        "--max-generation-attempts",
        type=int,
        default=6,
        help="Máximo de tentativas do gerador de rubricas por caso (padrão: 6)",
    )

    parser.add_argument(
        "--max-tokens",
        type=int,
        default=DEFAULT_BUDGET.max_tokens,
        help=f"Orçamento máximo de tokens por arquitetura (padrão: {DEFAULT_BUDGET.max_tokens})",
    )

    parser.add_argument(
        "--max-seconds",
        type=int,
        default=DEFAULT_BUDGET.max_seconds,
        help=f"Tempo máximo em segundos por arquitetura (padrão: {DEFAULT_BUDGET.max_seconds})",
    )

    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=DEFAULT_BUDGET.max_tool_calls,
        help=f"Máximo de chamadas de ferramenta por arquitetura (padrão: {DEFAULT_BUDGET.max_tool_calls})",
    )

    parser.add_argument(
        "--max-attempts",
        type=int,
        default=DEFAULT_BUDGET.max_attempts,
        help=f"Máximo de tentativas por arquitetura (padrão: {DEFAULT_BUDGET.max_attempts})",
    )

    parser.add_argument(
        "--case",
        type=Path,
        action="append",
        default=[],
        help="IssueCase JSON adicional (repetível), ex.: fixtures/cases/psf-requests-issue-7652.json",
    )

    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="Roda só estes case_id (repetível); depois rode sem --only para juntar tudo no relatório (o que já foi salvo não roda de novo)",
    )

    args = parser.parse_args()

    # Carrega as variáveis de ambiente
    load_dotenv()

    # 1. Carrega o snapshot congelado
    if not args.snapshot.exists():
        raise FileNotFoundError(
            f"Snapshot não encontrado: {args.snapshot}"
        )

    snapshot = load_selection_snapshot(args.snapshot)
    case = snapshot.selection.case

    if case is None:
        raise ValueError(
            "O snapshot não contém uma issue selecionada"
        )

    # 2. Recupera o modelo configurado
    model = get_llm_identifier()

    # 3. Carrega e valida as métricas da seleção
    selection_metrics = load_selection_metrics(
        args.selection_metrics,
        case,
        model,
    )

    print("\n========== CASO DO EXPERIMENTO ==========")
    print(f"Repositório: {case.repository}")
    print(f"Issue: #{case.issue_number}")
    print(f"Título: {case.title}")
    print(f"Commit SHA: {case.base_commit}")
    print(f"Python: {case.python_version}")
    print(f"Seed: {case.seed}")

    print("\n========== MÉTRICAS DA SELEÇÃO ==========")
    print(f"Modelo: {selection_metrics.model}")
    print(f"Chamadas ao modelo: {selection_metrics.model_calls}")
    print(f"Tokens de entrada: {selection_metrics.input_tokens}")
    print(f"Tokens de saída: {selection_metrics.output_tokens}")
    print(f"Latência: {selection_metrics.latency_seconds:.2f} s")
    print(f"Status do custo: {selection_metrics.cost_status}")

    if selection_metrics.cost_usd is not None:
        print(
            f"Custo da seleção: "
            f"US$ {selection_metrics.cost_usd:.8f}"
        )
    else:
        print(
            "Custo da seleção indisponível; "
            "o total também poderá ficar indisponível."
        )

    # 4. Inicializa o LLM
    llm = create_llm()

    # 5. Inicializa as três arquiteturas
    resolvers = {
        "workflow": WorkflowResolver(llm=llm),
        "single_agent": SingleAgentResolver(llm=llm),
        "multi_agent": MultiAgentResolver(llm=llm),
    }

    # 6. Inicializa o avaliador independente
    evaluator = IssueEvaluator(
        ArtifactStore(),
        LLMProposer(llm),
        max_generation_attempts=args.max_generation_attempts,
        judge=LLMJudge(llm),
    )

    # 7. Converte as métricas da seleção em uma etapa adicional
    other_stages = {
        "seleção de issue": [selection_metrics],
    }

    budget = Budget(
        max_attempts=args.max_attempts,
        max_tool_calls=args.max_tool_calls,
        max_seconds=args.max_seconds,
        max_tokens=args.max_tokens,
    )

    print("\n========== ORÇAMENTO DO EXPERIMENTO ==========")
    print(f"Tentativas: {budget.max_attempts}")
    print(f"Chamadas de ferramenta: {budget.max_tool_calls}")
    print(f"Tempo máximo: {budget.max_seconds} s")
    print(f"Tokens máximos: {budget.max_tokens}")

    with tempfile.TemporaryDirectory() as tmp:
        env = SandboxEnvironmentManager(
            backend=args.backend,
            base_temp_dir=Path(tmp),
        )

        # 8. Executa o experimento (caso do snapshot + casos adicionais, filtrados por --only)
        cases = [case, *(IssueCase.model_validate_json(p.read_text(encoding="utf-8")) for p in args.case)]
        if args.only:
            cases = [c for c in cases if c.case_id in args.only]
            if not cases:
                raise ValueError(f"Nenhum caso corresponde a --only {args.only}")
        run_experiment(
            cases=cases,
            env=env,
            resolvers=resolvers,
            evaluator=evaluator,
            budget=budget,
            out_dir=args.out,
            model=model,
            other_stages=other_stages,
        )

    print(f"\nRelatório: {args.out / 'report.md'}")


if __name__ == "__main__":
    main()
