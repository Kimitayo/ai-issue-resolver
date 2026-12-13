
"""Custo, consolidação por arquitetura e tabelas do relatório.

O relatório separa os custos de seleção, geração, resolução e avaliação.
Os valores ausentes permanecem None, nunca são convertidos artificialmente em zero.
"""
import math
import os

from collections.abc import Iterable
from statistics import mean
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from src.common.schemas import (
    Architecture,
    EvaluationResult,
    Metrics,
    ResolutionResult,
)
from src.evaluation.generator import GenerationReport


ARCHITECTURES: tuple[Architecture, ...] = (
    "workflow",
    "single_agent",
    "multi_agent",
)


class StageMetric(Protocol):
    """Interface mínima das métricas utilizadas no relatório por etapa."""

    input_tokens: int | None
    output_tokens: int | None
    latency_seconds: float
    cost_usd: float | None


class Price(BaseModel):
    model_config = ConfigDict(frozen=True)

    input_per_million: float
    output_per_million: float
    as_of: str
    valid_until: str | None
    source: str


PRICES: dict[str, Price] = {
    "gemini-3.8-flash": Price(
        input_per_million=0.75,
        output_per_million=3.75,
        as_of="2026-12-12",
        valid_until="2026-12-31",
        source="https://ai.google.dev/gemini-api/docs/pricing",
    ),
}


def _price_for_model(model: str) -> Price | None:
    """
    Recupera o preço configurado para o provedor e modelo.

    Preços genéricos configurados no .env têm prioridade.
    A tabela histórica é mantida para o Gemini.
    """

    if "::" in model:
        provider, model_name = model.split("::", 1)
    else:
        provider = os.getenv("LLM_PROVIDER", "google").strip().lower()
        model_name = model

    input_raw = os.getenv(
        "LLM_INPUT_PRICE_PER_1M_USD", ""
    ).strip()

    output_raw = os.getenv(
        "LLM_OUTPUT_PRICE_PER_1M_USD", ""
    ).strip()

    if provider in {"google", "gemini"}:
        input_raw = (
            input_raw
            or os.getenv("GEMINI_INPUT_PRICE_PER_1M_USD", "").strip()
        )

        output_raw = (
            output_raw
            or os.getenv("GEMINI_OUTPUT_PRICE_PER_1M_USD", "").strip()
        )

    if input_raw or output_raw:

        if not input_raw or not output_raw:
            return None

        try:
            input_price = float(input_raw)
            output_price = float(output_raw)

        except ValueError:
            return None

        if (
            not math.isfinite(input_price)
            or not math.isfinite(output_price)
            or input_price < 0
            or output_price < 0
        ):
            return None

        return Price(
            input_per_million=input_price,
            output_per_million=output_price,
            as_of=os.getenv(
                "LLM_PRICE_AS_OF",
                "Configuração manual",
            ),
            valid_until=None,
            source=os.getenv(
                "LLM_PRICE_SOURCE",
                "Configuração do arquivo .env",
            ),
        )

    if provider in {"google", "gemini"}:
        return PRICES.get(model_name)

    return None


def cost_usd(
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
) -> float | None:
    """Calcula o custo com base na tabela de preços registrada."""

    price = _price_for_model(model)

    if price is None:
        return None

    if input_tokens is None or output_tokens is None:
        return None

    return round(
        (
            input_tokens * price.input_per_million
            + output_tokens * price.output_per_million
        ) / 1_000_000,
        8,
    )


def with_cost(metrics: Metrics, model: str) -> Metrics:
    """Preserva o custo informado ou calcula quando possível."""

    if metrics.cost_usd is not None:
        return metrics

    return metrics.model_copy(
        update={
            "cost_usd": cost_usd(
                model,
                metrics.input_tokens,
                metrics.output_tokens,
            )
        }
    )


class Run(BaseModel):
    """Uma arquitetura executada sobre um caso."""

    model_config = ConfigDict(frozen=True)

    resolution: ResolutionResult
    evaluation: EvaluationResult


class ArchitectureSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    architecture: Architecture
    submitted: int
    passed: int
    success_rate: float | None
    invalid_evaluations: int
    budget_exceeded: int
    mean_input_tokens: float | None
    mean_output_tokens: float | None
    mean_latency_seconds: float | None
    mean_cost_usd: float | None
    cost_per_success_usd: float | None
    mean_attempts: float | None
    mean_tool_calls: float | None
    runs_missing_tokens: int


def _mean(values: Iterable[float | None]) -> float | None:
    known = [value for value in values if value is not None]

    return round(mean(known), 6) if known else None


def summarize(
    runs: list[Run],
    model: str,
) -> list[ArchitectureSummary]:
    """Consolida resultados e métricas por arquitetura."""

    summaries = []

    for arch in ARCHITECTURES:
        mine = [
            run
            for run in runs
            if run.resolution.architecture == arch
        ]

        for run in mine:
            if (
                run.evaluation.architecture != arch
                or run.evaluation.case_id != run.resolution.case_id
            ):
                raise ValueError(
                    f"Avaliação não corresponde à resolução "
                    f"de {arch} em {run.resolution.case_id}"
                )

        metrics = [
            with_cost(run.resolution.metrics, model)
            for run in mine
        ]

        passed = sum(
            run.evaluation.status == "passed"
            for run in mine
        )

        costs = [metric.cost_usd for metric in metrics]

        total_cost = (
            sum(costs)
            if costs and None not in costs
            else None
        )

        summaries.append(
            ArchitectureSummary(
                architecture=arch,
                submitted=len(mine),
                passed=passed,
                success_rate=(
                    round(passed / len(mine), 6)
                    if mine else None
                ),
                invalid_evaluations=sum(
                    run.evaluation.status == "invalid_evaluation"
                    for run in mine
                ),
                budget_exceeded=sum(
                    run.resolution.status == "budget_exceeded"
                    for run in mine
                ),
                mean_input_tokens=_mean(
                    metric.input_tokens for metric in metrics
                ),
                mean_output_tokens=_mean(
                    metric.output_tokens for metric in metrics
                ),
                mean_latency_seconds=_mean(
                    metric.latency_seconds for metric in metrics
                ),
                mean_cost_usd=_mean(costs),
                cost_per_success_usd=(
                    round(total_cost / passed, 8)
                    if total_cost is not None and passed
                    else None
                ),
                mean_attempts=_mean(
                    run.resolution.attempts for run in mine
                ),
                mean_tool_calls=_mean(
                    metric.tool_calls for metric in metrics
                ),
                runs_missing_tokens=sum(
                    metric.input_tokens is None
                    or metric.output_tokens is None
                    for metric in metrics
                ),
            )
        )

    return summaries


class StageCost(BaseModel):
    """Métricas consolidadas de uma etapa do experimento."""

    model_config = ConfigDict(frozen=True)

    stage: str
    input_tokens: int | None
    output_tokens: int | None
    latency_seconds: float
    cost_usd: float | None
    model_calls: int | None = None


def _stage(
    name: str,
    metrics: list[StageMetric],
    model: str,
) -> StageCost:
    """Consolida métricas de uma etapa, inclusive da seleção."""

    costs = [
        metric.cost_usd
        if metric.cost_usd is not None
        else cost_usd(
            model,
            metric.input_tokens,
            metric.output_tokens,
        )
        for metric in metrics
    ]

    def total(field):
        values = [
            getattr(metric, field)
            for metric in metrics
        ]

        return None if None in values else sum(values)

    # A seleção possui model_calls; as outras etapas ainda não
    # registram essa métrica de maneira compartilhada.
    model_calls_values = [
        getattr(metric, "model_calls", None)
        for metric in metrics
    ]

    total_model_calls = (
        None
        if not model_calls_values or None in model_calls_values
        else sum(model_calls_values)
    )

    return StageCost(
        stage=name,
        input_tokens=total("input_tokens"),
        output_tokens=total("output_tokens"),
        latency_seconds=round(
            sum(metric.latency_seconds for metric in metrics),
            6,
        ),
        cost_usd=(
            None
            if None in costs
            else round(sum(costs), 8)
        ),
        model_calls=total_model_calls,
    )


def stage_costs(
    generations: list[GenerationReport],
    runs: list[Run],
    model: str,
    other_stages: dict[str, list[StageMetric]] | None = None,
) -> list[StageCost]:
    """Calcula custos separados e o total ponta a ponta."""

    stages = [
        _stage(name, metrics, model)
        for name, metrics in (other_stages or {}).items()
    ]

    stages.append(
        _stage(
            "geração de rubricas",
            [generation.metrics for generation in generations],
            model,
        )
    )

    for arch in ARCHITECTURES:
        mine = [
            run.resolution.metrics
            for run in runs
            if run.resolution.architecture == arch
        ]

        if mine:
            stages.append(
                _stage(f"resolução: {arch}", mine, model)
            )

    stages.append(
        _stage(
            "avaliação",
            [run.evaluation.metrics for run in runs],
            model,
        )
    )

    every = list(stages)

    stages.append(
        StageCost(
            stage="total ponta a ponta",
            input_tokens=(
                None
                if any(s.input_tokens is None for s in every)
                else sum(s.input_tokens for s in every)
            ),
            output_tokens=(
                None
                if any(s.output_tokens is None for s in every)
                else sum(s.output_tokens for s in every)
            ),
            latency_seconds=round(
                sum(s.latency_seconds for s in every),
                6,
            ),
            cost_usd=(
                None
                if any(s.cost_usd is None for s in every)
                else round(
                    sum(s.cost_usd for s in every),
                    8,
                )
            ),
        )
    )

    return stages


def _fmt(value, kind="num") -> str:
    if value is None:
        return "—"

    if kind == "pct":
        return f"{value * 100:.0f}%"

    if kind == "usd":
        return f"US$ {value:.6f}"

    return (
        f"{value:.2f}"
        if isinstance(value, float)
        else str(value)
    )


def render_markdown(
    runs: list[Run],
    generations: list[GenerationReport],
    model: str,
    other_stages: dict[str, list[StageMetric]] | None = None,
) -> str:
    """Gera o relatório geral, incluindo os custos de seleção."""

    price = _price_for_model(model)

    lines = [
        f"Modelo: `{model}`. "
        + (
            f"Preço: US$ {price.input_per_million} / "
            f"{price.output_per_million} por milhão de tokens "
            f"de entrada / saída, consultado em {price.as_of} "
            f"({price.source})."
            if price
            else "Preço não registrado: custo —."
        ),
        "",
        "| Arquitetura | Acerto | Aprovados/submetidos | "
        "Avaliação inválida | Orçamento estourado | "
        "Tokens entrada | Tokens saída | Latência (s) | "
        "Custo médio | Custo por acerto | Tentativas | "
        "Chamadas de ferramenta |",
        "|" + "---|" * 12,
    ]

    for summary in summarize(runs, model):
        lines.append(
            f"| {summary.architecture} "
            f"| {_fmt(summary.success_rate, 'pct')} "
            f"| {summary.passed}/{summary.submitted} "
            f"| {summary.invalid_evaluations} "
            f"| {summary.budget_exceeded} "
            f"| {_fmt(summary.mean_input_tokens)} "
            f"| {_fmt(summary.mean_output_tokens)} "
            f"| {_fmt(summary.mean_latency_seconds)} "
            f"| {_fmt(summary.mean_cost_usd, 'usd')} "
            f"| {_fmt(summary.cost_per_success_usd, 'usd')} "
            f"| {_fmt(summary.mean_attempts)} "
            f"| {_fmt(summary.mean_tool_calls)} |"
        )

    cases = sorted({
        run.resolution.case_id
        for run in runs
    })

    by_key = {
        (run.resolution.case_id, run.resolution.architecture): run
        for run in runs
    }

    lines += [
        "",
        "| Caso | " + " | ".join(ARCHITECTURES) + " |",
        "|" + "---|" * (len(ARCHITECTURES) + 1),
    ]

    for case_id in cases:
        cells = []

        for arch in ARCHITECTURES:
            run = by_key.get((case_id, arch))

            cells.append(
                "—"
                if run is None
                else (
                    f"{run.evaluation.status} "
                    f"({run.evaluation.score:.0f})"
                )
            )

        lines.append(
            f"| {case_id} | " + " | ".join(cells) + " |"
        )

    invalid = [
        generation
        for generation in generations
        if generation.status == "invalid_case"
    ]

    if invalid:
        lines += [
            "",
            "Casos fora do benchmark (geração inválida):",
            "",
        ]

        lines += [
            f"- `{generation.case_id}`: "
            f"{generation.attempts} tentativas; "
            f"último motivo: "
            f"{generation.failures[-1] if generation.failures else '—'}"
            for generation in invalid
        ]

    lines += [
        "",
        "| Etapa | Chamadas ao modelo | Tokens entrada | "
        "Tokens saída | Latência (s) | Custo |",
        "|---|---|---|---|---|---|",
    ]

    stages = stage_costs(
        generations,
        runs,
        model,
        other_stages=other_stages,
    )

    lines += [
        f"| {stage.stage} "
        f"| {_fmt(stage.model_calls)} "
        f"| {_fmt(stage.input_tokens)} "
        f"| {_fmt(stage.output_tokens)} "
        f"| {_fmt(stage.latency_seconds)} "
        f"| {_fmt(stage.cost_usd, 'usd')} |"
        for stage in stages
    ]

    return "\n".join(lines) + "\n"
