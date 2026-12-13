
"""Orquestrador do experimento.

Executa as três arquiteturas sobre o mesmo caso congelado.
Gera uma única rubrica, avalia cada resultado e consolida
os custos das etapas, incluindo a seleção da issue.
"""

import time
from pathlib import Path

from src.common.contracts import EnvironmentManager, Resolver
from src.common.schemas import (
    Architecture,
    Budget,
    IssueCase,
    Metrics,
    ResolutionResult,
)
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.generator import (
    InvalidCaseError,
    load_generation_reports,
)
from src.evaluation.metrics import (
    Run,
    StageMetric,
    render_markdown,
)


def _resolve(
    case: IssueCase,
    arch: Architecture,
    resolver: Resolver,
    env: EnvironmentManager,
    budget: Budget,
) -> ResolutionResult:
    """Executa uma arquitetura em um workspace isolado."""

    workspace = env.prepare(case, arch)
    start = time.perf_counter()

    try:
        result = resolver.resolve(
            case,
            env.tools(workspace),
            budget,
        )

    except Exception as exc:
        return ResolutionResult(
            case_id=case.case_id,
            architecture=arch,
            diagnosis=(
                f"Resolver lançou {type(exc).__name__}: {exc}"
            )[:2000],
            patch="",
            attempts=0,
            status="failed",
            metrics=Metrics(
                latency_seconds=time.perf_counter() - start,
                tool_calls=0,
            ),
        )

    finally:
        env.cleanup(workspace)

    if (
        result.case_id,
        result.architecture,
    ) != (
        case.case_id,
        arch,
    ):
        raise ValueError(
            f"Resolver de {arch} devolveu resultado "
            "de outro caso ou arquitetura"
        )

    # A verificação do limite será substituída por timeout real
    # quando o executor Docker do integrante 2 estiver integrado.
    if (
        result.metrics.latency_seconds > budget.max_seconds
        and result.status == "candidate"
    ):
        result = result.model_copy(
            update={"status": "budget_exceeded"}
        )

    return result


def run_experiment(
    cases: list[IssueCase],
    env: EnvironmentManager,
    resolvers: dict[Architecture, Resolver],
    evaluator: IssueEvaluator,
    budget: Budget,
    out_dir: Path,
    model: str,
    other_stages: dict[str, list[StageMetric]] | None = None,
) -> list[Run]:
    """Executa e avalia o benchmark, consolidando todas as etapas."""

    runs_dir = Path(out_dir) / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    runs: list[Run] = []

    for case in cases:

        # 1. Gera a rubrica uma única vez
        workspace = env.prepare(case, "evaluation")

        try:
            rubrics = evaluator.generate(
                case,
                env.evaluation_tools(workspace),
            )

        except InvalidCaseError as exc:
            print(
                f"[{case.case_id}] fora do benchmark: {exc}"
            )
            continue

        finally:
            env.cleanup(workspace)

        # 2. Executa cada arquitetura
        for arch, resolver in resolvers.items():

            saved = runs_dir / (
                f"{case.case_id}__{arch}.json"
            )

            # Retoma execuções já salvas
            if saved.exists():
                runs.append(
                    Run.model_validate_json(
                        saved.read_text("utf-8")
                    )
                )
                continue

            result = _resolve(
                case,
                arch,
                resolver,
                env,
                budget,
            )

            # 3. Avalia o resultado em ambiente independente
            workspace = env.prepare(
                case,
                "evaluation",
            )

            try:
                evaluation = evaluator.evaluate(
                    case,
                    rubrics,
                    result,
                    env.evaluation_tools(workspace),
                )

            finally:
                env.cleanup(workspace)

            # 4. Persiste a execução
            run = Run(
                resolution=result,
                evaluation=evaluation,
            )

            saved.write_text(
                run.model_dump_json(indent=2),
                encoding="utf-8",
            )

            runs.append(run)

            print(
                f"[{case.case_id}] {arch}: "
                f"{result.status} -> "
                f"{evaluation.status} "
                f"({evaluation.score:.0f})"
            )

    # 5. Consolida geração, arquiteturas, avaliação e seleção
    # só as gerações dos casos deste experimento (o armazenamento guarda as de rodadas anteriores)
    case_ids = {case.case_id for case in cases}
    report = render_markdown(
        runs,
        [g for g in load_generation_reports(evaluator.store) if g.case_id in case_ids],
        model,
        other_stages=other_stages,
    )

    Path(out_dir).mkdir(
        parents=True,
        exist_ok=True,
    )

    (Path(out_dir) / "report.md").write_text(
        report,
        encoding="utf-8",
    )

    return runs
