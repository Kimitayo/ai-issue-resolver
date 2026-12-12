"""Orquestrador do experimento: o mesmo caso, as três arquiteturas, a mesma avaliação.

Para cada caso, em sequência (uma arquitetura por vez, para a latência não sofrer interferência):
  1. workspace de avaliação -> Evaluator.generate (rubrica e testes congelados) -> cleanup;
     caso inválido sai do benchmark antes das arquiteturas e é registrado;
  2. para cada arquitetura: workspace novo -> Resolver.resolve com ferramentas PÚBLICAS e o mesmo
     orçamento -> cleanup;
  3. para cada resultado: workspace de avaliação novo -> Evaluator.evaluate -> cleanup;
  4. grava cada Run em JSON (retomável) e, no fim, o relatório em markdown.

Todas as peças são injetadas (seletor, ambiente, resolvedores, avaliador): o que ainda não existe
entra como placeholder e é trocado sem mexer aqui. Ver src/experiment/README.md.
"""
import time
from pathlib import Path

from src.common.contracts import EnvironmentManager, Resolver
from src.common.schemas import Architecture, Budget, IssueCase, Metrics, ResolutionResult
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.generator import InvalidCaseError, load_generation_reports
from src.evaluation.metrics import Run, render_markdown


def _resolve(case: IssueCase, arch: Architecture, resolver: Resolver, env: EnvironmentManager,
             budget: Budget) -> ResolutionResult:
    workspace = env.prepare(case, arch)
    start = time.perf_counter()
    try:
        result = resolver.resolve(case, env.tools(workspace), budget)
    except Exception as exc:  # resolver que quebra conta como falha dele, no denominador
        return ResolutionResult(case_id=case.case_id, architecture=arch,
                                diagnosis=f'Resolver lançou {type(exc).__name__}: {exc}'[:2000], patch='',
                                attempts=0, status='failed',
                                metrics=Metrics(latency_seconds=time.perf_counter() - start, tool_calls=0))
    finally:
        env.cleanup(workspace)
    if (result.case_id, result.architecture) != (case.case_id, arch):
        raise ValueError(f'Resolver de {arch} devolveu resultado de outro caso ou arquitetura')
    # shortcut: o orçamento de tempo é checado depois, não interrompido de fora; trocar por
    # timeout no processo/contêiner quando o executor do integrante 2 existir
    if result.metrics.latency_seconds > budget.max_seconds and result.status == 'candidate':
        result = result.model_copy(update={'status': 'budget_exceeded'})
    return result


def run_experiment(cases: list[IssueCase], env: EnvironmentManager, resolvers: dict[Architecture, Resolver],
                   evaluator: IssueEvaluator, budget: Budget, out_dir: Path, model: str) -> list[Run]:
    runs_dir = Path(out_dir) / 'runs'
    runs_dir.mkdir(parents=True, exist_ok=True)
    runs: list[Run] = []
    for case in cases:
        workspace = env.prepare(case, 'evaluation')
        try:
            rubrics = evaluator.generate(case, env.evaluation_tools(workspace))
        except InvalidCaseError as exc:
            print(f'[{case.case_id}] fora do benchmark: {exc}')
            continue
        finally:
            env.cleanup(workspace)

        for arch, resolver in resolvers.items():
            saved = runs_dir / f'{case.case_id}__{arch}.json'
            if saved.exists():  # retoma de onde parou sem gastar de novo
                runs.append(Run.model_validate_json(saved.read_text('utf-8')))
                continue
            result = _resolve(case, arch, resolver, env, budget)
            workspace = env.prepare(case, 'evaluation')
            try:
                evaluation = evaluator.evaluate(case, rubrics, result, env.evaluation_tools(workspace))
            finally:
                env.cleanup(workspace)
            run = Run(resolution=result, evaluation=evaluation)
            saved.write_text(run.model_dump_json(indent=2), encoding='utf-8')
            runs.append(run)
            print(f'[{case.case_id}] {arch}: {result.status} -> {evaluation.status} ({evaluation.score:.0f})')

    report = render_markdown(runs, load_generation_reports(evaluator.store), model)
    (Path(out_dir) / 'report.md').write_text(report, encoding='utf-8')
    return runs
