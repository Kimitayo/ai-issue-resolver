import pytest

from src.common.schemas import CriterionResult, EvaluationResult, Metrics, ResolutionResult
from src.evaluation.generator import GenerationReport, load_generation_reports
from src.evaluation.metrics import Run, cost_usd, render_markdown, stage_costs, summarize, with_cost
from src.evaluation.store import ArtifactStore

MODEL = 'gemini-3.8-flash'


def run(case, arch, status='passed', res_status='candidate', tokens=(1000, 200), latency=10.0, attempts=1):
    metrics = Metrics(input_tokens=tokens[0], output_tokens=tokens[1], latency_seconds=latency, tool_calls=5)
    gates = status == 'passed'
    return Run(
        resolution=ResolutionResult(case_id=case, architecture=arch, diagnosis='-', patch='x', attempts=attempts,
                                    status=res_status, metrics=metrics),
        evaluation=EvaluationResult(case_id=case, architecture=arch, rubric_id='r', score=100 if gates else 0,
                                    criteria=(CriterionResult(criterion_id='a', score=1 if gates else 0, evidence='-'),),
                                    status=status, reproduction_passed=gates, no_new_regressions=gates,
                                    security_passed=gates, metrics=Metrics(latency_seconds=1, tool_calls=2,
                                                                           input_tokens=0, output_tokens=0)))


def test_cost_uses_dated_price_table():
    # 1M de entrada a 0.75 + 1M de saída a 3.75
    assert cost_usd(MODEL, 1_000_000, 1_000_000) == 4.5
    assert cost_usd(MODEL, 1000, 200) == 0.0015
    assert cost_usd('unknown-model', 1000, 200) is None
    assert cost_usd(MODEL, None, 200) is None


def test_with_cost_keeps_reported_cost():
    m = Metrics(input_tokens=1000, output_tokens=200, latency_seconds=1, tool_calls=0, cost_usd=9.0)
    assert with_cost(m, MODEL).cost_usd == 9.0
    assert with_cost(m.model_copy(update={'cost_usd': None}), MODEL).cost_usd == 0.0015


def test_success_rate_counts_failures_timeouts_and_invalid_evaluations_in_denominator():
    runs = [run('c1', 'workflow'), run('c2', 'workflow', 'failed'),
            run('c3', 'workflow', 'failed', res_status='budget_exceeded'),
            run('c4', 'workflow', 'invalid_evaluation')]
    wf = next(s for s in summarize(runs, MODEL) if s.architecture == 'workflow')
    assert (wf.submitted, wf.passed, wf.success_rate) == (4, 1, 0.25)
    assert wf.invalid_evaluations == 1 and wf.budget_exceeded == 1
    assert wf.cost_per_success_usd == pytest.approx(0.006)


def test_missing_tokens_are_not_zero():
    runs = [run('c1', 'multi_agent', tokens=(1000, 200)), run('c2', 'multi_agent', tokens=(None, None))]
    ma = next(s for s in summarize(runs, MODEL) if s.architecture == 'multi_agent')
    assert ma.mean_input_tokens == 1000 and ma.runs_missing_tokens == 1
    assert ma.mean_cost_usd == 0.0015 and ma.cost_per_success_usd is None


def test_architecture_without_runs_has_no_rate():
    sa = next(s for s in summarize([run('c1', 'workflow')], MODEL) if s.architecture == 'single_agent')
    assert sa.submitted == 0 and sa.success_rate is None


def test_mismatched_evaluation_is_rejected():
    r = run('c1', 'workflow')
    bad = Run(resolution=r.resolution, evaluation=r.evaluation.model_copy(update={'architecture': 'multi_agent'}))
    with pytest.raises(ValueError):
        summarize([bad], MODEL)


def gen_report(case, status='frozen', tokens=(500, 100)):
    return GenerationReport(case_id=case, status=status, attempts=1 if status == 'frozen' else 3,
                            failures=() if status == 'frozen' else ('teste não reproduz',),
                            metrics=Metrics(input_tokens=tokens[0], output_tokens=tokens[1],
                                            latency_seconds=5, tool_calls=3))


def test_stage_costs_are_separate_and_total_sums_them():
    runs = [run('c1', 'workflow'), run('c1', 'single_agent'), run('c1', 'multi_agent')]
    stages = {s.stage: s for s in stage_costs([gen_report('c1')], runs, MODEL)}
    assert stages['geração de rubricas'].cost_usd == cost_usd(MODEL, 500, 100)
    assert stages['resolução: workflow'].input_tokens == 1000
    assert stages['avaliação'].cost_usd == 0
    total = stages['total ponta a ponta']
    assert total.input_tokens == 500 + 3 * 1000 and total.latency_seconds == 5 + 30 + 3


def test_unknown_stage_tokens_make_total_unknown():
    stages = stage_costs([gen_report('c1', tokens=(None, None))], [run('c1', 'workflow')], MODEL)
    assert stages[-1].cost_usd is None and stages[-1].input_tokens is None


def test_markdown_report_has_all_tables():
    runs = [run('c1', 'workflow'), run('c1', 'single_agent', 'failed'), run('c2', 'workflow')]
    md = render_markdown(runs, [gen_report('c1'), gen_report('c9', 'invalid_case')], MODEL)
    assert '| workflow | 100% | 2/2 |' in md
    assert '| c1 | passed (100) | failed (0) | — |' in md
    assert '`c9`: 3 tentativas; último motivo: teste não reproduz' in md
    assert 'consultado em 2026-12-12' in md and '| total ponta a ponta |' in md


def test_generation_reports_are_persisted(tmp_path):
    store = ArtifactStore(tmp_path / 'private_eval')
    for r in (gen_report('c1'), gen_report('c9', 'invalid_case')):
        store.record_generation(r.case_id, r.model_dump_json())
    assert [r.case_id for r in load_generation_reports(store)] == ['c1', 'c9']


def test_architecture_that_did_not_run_has_no_stage_row():
    names = [s.stage for s in stage_costs([gen_report('c1')], [run('c1', 'multi_agent')], MODEL)]
    assert 'resolução: multi_agent' in names and 'resolução: workflow' not in names



def test_selection_metrics_are_included_in_total():
    """Verifica a inclusão do custo da seleção no total ponta a ponta"""

    from datetime import datetime, timezone

    from src.selection.metrics import SelectionMetrics

    selection = SelectionMetrics(
        repository="psf/requests",
        seed=42,
        selection_status="selected",
        selected_issue_number=7661,
        model="gemini-3.8-flash",
        latency_seconds=493.63,
        input_tokens=13602,
        output_tokens=7378,
        model_calls=10,
        input_price_per_1m_usd=0.75,
        output_price_per_1m_usd=3.75,
        cost_usd=0.037869,
        cost_status="calculated",
        recorded_at_utc=datetime(
            2026, 12, 13, tzinfo=timezone.utc
        ),
    )

    runs = [
        run("c1", "workflow"),
        run("c1", "single_agent"),
        run("c1", "multi_agent"),
    ]

    stages = {
        stage.stage: stage
        for stage in stage_costs(
            [gen_report("c1")],
            runs,
            MODEL,
            other_stages={
                "seleção de issue": [selection],
            },
        )
    }

    selection_stage = stages["seleção de issue"]

    assert selection_stage.model_calls == 10
    assert selection_stage.input_tokens == 13602
    assert selection_stage.output_tokens == 7378
    assert selection_stage.cost_usd == pytest.approx(0.037869)

    total = stages["total ponta a ponta"]

    assert total.input_tokens == 17102
    assert total.output_tokens == 8078
    assert total.latency_seconds == pytest.approx(531.63)
    assert total.cost_usd == pytest.approx(0.043119)
