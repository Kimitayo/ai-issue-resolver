
"""Executa o experimento com a issue definitiva congelada em snapshot

Executa Workflow, Single Agent e Multi-Agent sobre o mesmo caso
Utiliza o snapshot versionado produzido pelo Issue Selector
Mantém o ambiente de fixture até a integração do integrante 2
"""

import argparse
import tempfile
from pathlib import Path

from dotenv import load_dotenv

from src.architectures.multi_agent.resolver import MultiAgentResolver
from src.architectures.single_agent import SingleAgentResolver
from src.architectures.workflow import WorkflowResolver
from src.common.config import DEFAULT_BUDGET, get_llm_model
from src.common.llm import create_llm
from src.evaluation.agents import GeminiJudge, GeminiProposer
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.store import ArtifactStore
from src.experiment.placeholders import FixtureEnvironmentManager
from src.experiment.runner import run_experiment
from src.selection.snapshot import load_selection_snapshot


DEFAULT_EXPERIMENT_SNAPSHOT = (
    Path("fixtures")
    / "selections"
    / "psf-requests-issue-7661-seed-42.json"
)


def main() -> None:
    """Monta e executa o experimento com o caso selecionado"""

    parser = argparse.ArgumentParser(
        description="Executa o experimento de resolução de issues"
    )

    parser.add_argument(
        "--out",
        type=Path,
        default=Path("results"),
        help="Diretório para salvar os resultados do experimento",
    )

    parser.add_argument(
        "--snapshot",
        type=Path,
        default=DEFAULT_EXPERIMENT_SNAPSHOT,
        help="Arquivo JSON da seleção congelada",
    )

    args = parser.parse_args()

    # Carrega as variáveis de ambiente
    load_dotenv()

    # Verifica a existência do snapshot
    if not args.snapshot.exists():
        raise FileNotFoundError(
            f"Snapshot não encontrado: {args.snapshot}"
        )

    # Carrega e valida o snapshot definitivo
    snapshot = load_selection_snapshot(args.snapshot)

    # Recupera o caso selecionado
    case = snapshot.selection.case

    if case is None:
        raise ValueError(
            "O snapshot não contém uma issue selecionada"
        )

    # Utiliza a mesma issue e o mesmo commit nas três arquiteturas
    cases = [case]

    print("\n========== CASO DO EXPERIMENTO ==========")
    print(f"Snapshot: {args.snapshot}")
    print(f"Repositório: {case.repository}")
    print(f"Issue: #{case.issue_number}")
    print(f"Título: {case.title}")
    print(f"Commit SHA: {case.base_commit}")
    print(f"Versão Python: {case.python_version}")
    print(f"Seed: {case.seed}")

    # Inicializa o modelo configurado no projeto
    model = get_llm_model()
    llm = create_llm()

    print(f"\nModelo LLM: {model}")

    # Inicializa as três arquiteturas
    resolvers = {
        "workflow": WorkflowResolver(llm=llm),
        "single_agent": SingleAgentResolver(llm=llm),
        "multi_agent": MultiAgentResolver(llm=llm),
    }

    # Inicializa o avaliador independente
    evaluator = IssueEvaluator(
        ArtifactStore(),
        GeminiProposer(llm),
        judge=GeminiJudge(llm),
    )

    with tempfile.TemporaryDirectory() as tmp:

        # PLACEHOLDER(integrante 2): substituir pelo EnvironmentManager real com Docker e isolamento

        env = FixtureEnvironmentManager(Path(tmp))

        # Executa o experimento com o caso congelado
        run_experiment(
            cases,
            env,
            resolvers,
            evaluator,
            DEFAULT_BUDGET,
            args.out,
            model,
        )

    print(f"\nRelatório em {args.out / 'report.md'}")


if __name__ == "__main__":
    main()
