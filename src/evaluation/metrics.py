"""Custo, consolidação por arquitetura e tabelas do relatório.

Custo é calculado aqui, a partir dos tokens e de uma tabela de preços única e datada,
para que as três arquiteturas usem exatamente a mesma regra (resolvers mandam cost_usd=None).
Valor ausente continua None; nunca vira 0.

Taxa de acerto = aprovados / casos válidos submetidos. Falha, timeout, budget_exceeded e
avaliação inválida ficam no denominador; avaliação inválida é contada à parte também.
Casos inválidos na geração saem antes e são listados separadamente.
"""
from collections.abc import Iterable
from statistics import mean

from pydantic import BaseModel, ConfigDict

from src.common.schemas import Architecture, EvaluationResult, Metrics, ResolutionResult
from src.evaluation.generator import GenerationReport

ARCHITECTURES: tuple[Architecture, ...] = ('workflow', 'single_agent', 'multi_agent')


class Price(BaseModel):
    model_config = ConfigDict(frozen=True)
    input_per_million: float
    output_per_million: float  # inclui tokens de raciocínio (thinking)
    as_of: str
    valid_until: str | None
    source: str


PRICES: dict[str, Price] = {
    # preço introdutório; a partir de 2027-01-01 passa a 1.50 / 7.50
    'gemini-3.8-flash': Price(input_per_million=0.75, output_per_million=3.75, as_of='2026-12-12',
                              valid_until='2026-12-31', source='https://ai.google.dev/gemini-api/docs/pricing'),
}


def cost_usd(model: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    price = PRICES.get(model)
    if price is None or input_tokens is None or output_tokens is None:
        return None
    return round((input_tokens * price.input_per_million + output_tokens * price.output_per_million) / 1e6, 8)


def with_cost(metrics: Metrics, model: str) -> Metrics:
    if metrics.cost_usd is not None:
        return metrics
    return metrics.model_copy(update={'cost_usd': cost_usd(model, metrics.input_tokens, metrics.output_tokens)})


class Run(BaseModel):
    """Uma arquitetura num caso: o que ela entregou e como foi avaliada."""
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
    known = [v for v in values if v is not None]
    return round(mean(known), 6) if known else None


def summarize(runs: list[Run], model: str) -> list[ArchitectureSummary]:
    summaries = []
    for arch in ARCHITECTURES:
        mine = [r for r in runs if r.resolution.architecture == arch]
        for r in mine:
            if r.evaluation.architecture != arch or r.evaluation.case_id != r.resolution.case_id:
                raise ValueError(f'Avaliação não corresponde à resolução de {arch} em {r.resolution.case_id}')
        metrics = [with_cost(r.resolution.metrics, model) for r in mine]
        passed = sum(r.evaluation.status == 'passed' for r in mine)
        costs = [m.cost_usd for m in metrics]
        total_cost = sum(costs) if costs and None not in costs else None
        summaries.append(ArchitectureSummary(
            architecture=arch, submitted=len(mine), passed=passed,
            success_rate=round(passed / len(mine), 6) if mine else None,
            invalid_evaluations=sum(r.evaluation.status == 'invalid_evaluation' for r in mine),
            budget_exceeded=sum(r.resolution.status == 'budget_exceeded' for r in mine),
            mean_input_tokens=_mean(m.input_tokens for m in metrics),
            mean_output_tokens=_mean(m.output_tokens for m in metrics),
            mean_latency_seconds=_mean(m.latency_seconds for m in metrics),
            mean_cost_usd=_mean(costs),
            cost_per_success_usd=round(total_cost / passed, 8) if total_cost is not None and passed else None,
            mean_attempts=_mean(r.resolution.attempts for r in mine),
            mean_tool_calls=_mean(m.tool_calls for m in metrics),
            runs_missing_tokens=sum(m.input_tokens is None or m.output_tokens is None for m in metrics)))
    return summaries


class StageCost(BaseModel):
    model_config = ConfigDict(frozen=True)
    stage: str
    input_tokens: int | None
    output_tokens: int | None
    latency_seconds: float
    cost_usd: float | None


def _stage(name: str, metrics: list[Metrics], model: str) -> StageCost:
    metrics = [with_cost(m, model) for m in metrics]

    def total(field):
        values = [getattr(m, field) for m in metrics]
        return None if None in values else sum(values)
    return StageCost(stage=name, input_tokens=total('input_tokens'), output_tokens=total('output_tokens'),
                     latency_seconds=round(sum(m.latency_seconds for m in metrics), 6),
                     cost_usd=None if None in (c := [m.cost_usd for m in metrics]) else round(sum(c), 8))


def stage_costs(generations: list[GenerationReport], runs: list[Run], model: str,
                other_stages: dict[str, list[Metrics]] | None = None) -> list[StageCost]:
    """Custo por etapa e total ponta a ponta. other_stages: seleção, preparação (de outros integrantes)."""
    stages = [_stage(name, ms, model) for name, ms in (other_stages or {}).items()]
    stages.append(_stage('geração de rubricas', [g.metrics for g in generations], model))
    for arch in ARCHITECTURES:
        mine = [r.resolution.metrics for r in runs if r.resolution.architecture == arch]
        if mine:  # arquitetura que não rodou fica fora, em vez de aparecer com custo 0
            stages.append(_stage(f'resolução: {arch}', mine, model))
    stages.append(_stage('avaliação', [r.evaluation.metrics for r in runs], model))
    every = list(stages)
    stages.append(StageCost(
        stage='total ponta a ponta',
        input_tokens=None if any(s.input_tokens is None for s in every) else sum(s.input_tokens for s in every),
        output_tokens=None if any(s.output_tokens is None for s in every) else sum(s.output_tokens for s in every),
        latency_seconds=round(sum(s.latency_seconds for s in every), 6),
        cost_usd=None if any(s.cost_usd is None for s in every) else round(sum(s.cost_usd for s in every), 8)))
    return stages


def _fmt(value, kind='num') -> str:
    if value is None:
        return '—'
    if kind == 'pct':
        return f'{value * 100:.0f}%'
    if kind == 'usd':
        return f'US$ {value:.6f}'
    return f'{value:.2f}' if isinstance(value, float) else str(value)


def render_markdown(runs: list[Run], generations: list[GenerationReport], model: str) -> str:
    """Tabelas para o README: por arquitetura, por issue, casos inválidos e custo por etapa."""
    price = PRICES.get(model)
    lines = [f'Modelo: `{model}`. ' + (f'Preço: US$ {price.input_per_million} / {price.output_per_million} '
                                       f'por milhão de tokens de entrada / saída, consultado em {price.as_of} '
                                       f'({price.source}).' if price else 'Preço não registrado: custo —.'), '',
             '| Arquitetura | Acerto | Aprovados/submetidos | Avaliação inválida | Orçamento estourado | '
             'Tokens entrada | Tokens saída | Latência (s) | Custo médio | Custo por acerto | Tentativas | '
             'Chamadas de ferramenta |',
             '|' + '---|' * 12]
    for s in summarize(runs, model):
        lines.append(f'| {s.architecture} | {_fmt(s.success_rate, "pct")} | {s.passed}/{s.submitted} | '
                     f'{s.invalid_evaluations} | {s.budget_exceeded} | {_fmt(s.mean_input_tokens)} | '
                     f'{_fmt(s.mean_output_tokens)} | {_fmt(s.mean_latency_seconds)} | '
                     f'{_fmt(s.mean_cost_usd, "usd")} | {_fmt(s.cost_per_success_usd, "usd")} | '
                     f'{_fmt(s.mean_attempts)} | {_fmt(s.mean_tool_calls)} |')
    cases = sorted({r.resolution.case_id for r in runs})
    by_key = {(r.resolution.case_id, r.resolution.architecture): r for r in runs}
    lines += ['', '| Caso | ' + ' | '.join(ARCHITECTURES) + ' |', '|' + '---|' * (len(ARCHITECTURES) + 1)]
    for case_id in cases:
        cells = []
        for arch in ARCHITECTURES:
            r = by_key.get((case_id, arch))
            cells.append('—' if r is None else f'{r.evaluation.status} ({r.evaluation.score:.0f})')
        lines.append(f'| {case_id} | ' + ' | '.join(cells) + ' |')
    invalid = [g for g in generations if g.status == 'invalid_case']
    if invalid:
        lines += ['', 'Casos fora do benchmark (geração inválida):', '']
        lines += [f'- `{g.case_id}`: {g.attempts} tentativas; último motivo: {g.failures[-1] if g.failures else "—"}'
                  for g in invalid]
    lines += ['', '| Etapa | Tokens entrada | Tokens saída | Latência (s) | Custo |', '|---|---|---|---|---|']
    lines += [f'| {s.stage} | {_fmt(s.input_tokens)} | {_fmt(s.output_tokens)} | {_fmt(s.latency_seconds)} | '
              f'{_fmt(s.cost_usd, "usd")} |' for s in stage_costs(generations, runs, model)]
    return '\n'.join(lines) + '\n'
