"""Roda o experimento: python -m src.experiment [--out results]

Executa as três arquiteturas e a avaliação independente (gerador e juiz Gemini).
Placeholders marcados com PLACEHOLDER(integrante N); ver src/experiment/README.md.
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
from src.common.schemas import IssueCase
from src.evaluation.agents import GeminiJudge, GeminiProposer
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.store import ArtifactStore
from src.experiment.placeholders import FixtureEnvironmentManager
from src.experiment.runner import run_experiment


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=Path('results'))
    args = parser.parse_args()
    load_dotenv()
    model, llm = get_llm_model(), create_llm()

    # PLACEHOLDER(integrante 1): trocar pela lista congelada do Selector.select(library, DEFAULT_SEED)
    cases = [IssueCase.model_validate_json(Path('fixtures/issue.json').read_text())]

    resolvers = {
        'workflow': WorkflowResolver(llm=llm),
        'single_agent': SingleAgentResolver(llm=llm),
        'multi_agent': MultiAgentResolver(llm=llm),
    }

    evaluator = IssueEvaluator(ArtifactStore(), GeminiProposer(llm), judge=GeminiJudge(llm))
    with tempfile.TemporaryDirectory() as tmp:
        # PLACEHOLDER(integrante 2): trocar pelo EnvironmentManager real (Docker, sem rede)
        env = FixtureEnvironmentManager(Path(tmp))
        run_experiment(cases, env, resolvers, evaluator, DEFAULT_BUDGET, args.out, model)
    print(f'Relatório em {args.out / "report.md"}')


if __name__ == '__main__':
    main()
