
"""Executa o experimento com a issue real congelada no snapshot de seleção

Executa as três arquiteturas e a avaliação independente com Gemini
Utiliza o snapshot produzido pelo Issue Selector do integrante 1
Mantém o ambiente de fixture como placeholder até a integração do integrante 2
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


def main() -> None:
    """Monta e executa o experimento com a issue selecionada"""

    parser = argparse.ArgumentParser(
        description="Executa o experimento de resolução de issues"
    )

    parser.add_argument(
        '--out',
        type=Path,
        default=Path('results'),
        help='Diretório para salvar os resultados do experimento',
    )

    parser.add_argument(
        '--snapshot',
        type=Path,
        default=Path(
            'results/selections/'
            'psf-requests-issue-7651-seed-42.json'
        ),
        help='Arquivo JSON da seleção congelada',
    )

    args = parser.parse_args()

    # Carrega as variáveis de ambiente
    load_dotenv()

    # Carrega e valida o snapshot produzido pelo integrante 1
    snapshot = load_selection_snapshot(args.snapshot)

    # Recupera a issue selecionada
    case = snapshot.selection.case

    if case is None:
        raise ValueError(
            "O snapshot não contém uma issue selecionada"
        )

    # Utiliza a mesma issue nas três arquiteturas
    cases = [case]

    print("\n========== CASO DO EXPERIMENTO ==========")
    print(f"Repositório: {case.repository}")
    print(f"Issue: #{case.issue_number}")
    print(f"Título: {case.title}")
    print(f"Commit SHA: {case.base_commit}")
    print(f"Versão Python: {case.python_version}")
    print(f"Seed: {case.seed}")

    # Inicializa o modelo configurado no projeto
    model = get_llm_model()
    llm = create_llm()

    # Inicializa as três arquiteturas
    resolvers = {
        'workflow': WorkflowResolver(llm=llm),
        'single_agent': SingleAgentResolver(llm=llm),
        'multi_agent': MultiAgentResolver(llm=llm),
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

        # Executa o experimento com a issue congelada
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


if __name__ == '__main__':
    main()
