"""Reavalia execuções salvas com o avaliador atual, sem rodar as arquiteturas de novo.

Usa os patches e métricas de resolução gravados em <origem>/runs, as rubricas já congeladas
em private_eval/ e um workspace de avaliação novo para cada execução. Serve para aplicar uma
correção do avaliador igualmente a todas as arquiteturas.

    python -m src.experiment.reevaluate --from results/three-cases --out results/three-cases-v2 \
        --case fixtures/cases/psf-requests-issue-7652.json --case fixtures/cases/psf-requests-issue-7659.json
"""
import argparse
import tempfile
from pathlib import Path

from dotenv import load_dotenv

from src.common.config import get_llm_identifier
from src.common.contracts import EnvironmentManager
from src.common.schemas import IssueCase
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.generator import load_generation_reports
from src.evaluation.metrics import Run, render_markdown


def reevaluate(runs_dir: Path, out_dir: Path, cases: list[IssueCase], env: EnvironmentManager,
               evaluator: IssueEvaluator, model: str, other_stages=None) -> list[Run]:
    by_id = {c.case_id: c for c in cases}
    (out_dir / 'runs').mkdir(parents=True, exist_ok=True)
    runs = []
    for saved in sorted(Path(runs_dir).glob('*.json')):
        old = Run.model_validate_json(saved.read_text('utf-8'))
        case = by_id.get(old.resolution.case_id)
        if case is None:
            continue
        rubrics = evaluator.store.load(case.case_id).rubrics
        workspace = env.prepare(case, 'evaluation')
        try:
            evaluation = evaluator.evaluate(case, rubrics, old.resolution, env.evaluation_tools(workspace))
        finally:
            env.cleanup(workspace)
        run = Run(resolution=old.resolution, evaluation=evaluation)
        (out_dir / 'runs' / saved.name).write_text(run.model_dump_json(indent=2), encoding='utf-8')
        runs.append(run)
        print(f'[{case.case_id}] {old.resolution.architecture}: {old.evaluation.status} -> {evaluation.status} '
              f'({evaluation.score:.0f})')
    generations = [g for g in load_generation_reports(evaluator.store) if g.case_id in by_id]
    (out_dir / 'report.md').write_text(render_markdown(runs, generations, model, other_stages=other_stages),
                                       encoding='utf-8')
    return runs


def main() -> None:
    from src.common.llm import create_llm
    from src.environments.adapter import SandboxEnvironmentManager
    from src.evaluation.agents import LLMJudge
    from src.evaluation.store import ArtifactStore
    from src.experiment.__main__ import DEFAULT_SELECTION_METRICS, DEFAULT_SNAPSHOT, load_selection_metrics
    from src.selection.snapshot import load_selection_snapshot

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--from', dest='source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument('--selection-metrics', type=Path, default=DEFAULT_SELECTION_METRICS)
    parser.add_argument('--case', type=Path, action='append', default=[])
    args = parser.parse_args()
    load_dotenv()
    model = get_llm_identifier()
    case = load_selection_snapshot(args.snapshot).selection.case
    cases = [case, *(IssueCase.model_validate_json(p.read_text('utf-8')) for p in args.case)]
    selection = load_selection_metrics(args.selection_metrics, case, model)
    evaluator = IssueEvaluator(ArtifactStore(), judge=LLMJudge(create_llm()))
    with tempfile.TemporaryDirectory() as tmp:
        env = SandboxEnvironmentManager(backend='docker', base_temp_dir=Path(tmp))
        reevaluate(args.source / 'runs', args.out, cases, env, evaluator, model,
                   other_stages={'seleção de issue': [selection]})
    print(f'Relatório: {args.out / "report.md"}')


if __name__ == '__main__':
    main()
