from src.experiment.reevaluate import reevaluate
from src.experiment.runner import run_experiment
from tests.experiment.test_runner import BUDGET, CASE, setup  # noqa: F401  (fixture)


def test_reevaluates_saved_runs_without_calling_resolvers(setup):  # noqa: F811
    env, evaluator, resolvers, out = setup
    run_experiment([CASE], env, resolvers, evaluator, BUDGET, out, 'm')
    calls = {a: r.calls for a, r in resolvers.items()}
    runs = reevaluate(out / 'runs', out.parent / 'v2', [CASE], env, evaluator, 'm')
    assert {a: r.calls for a, r in resolvers.items()} == calls
    assert {r.resolution.architecture: r.evaluation.status for r in runs} == {
        'workflow': 'passed', 'single_agent': 'failed', 'multi_agent': 'failed'}
    assert (out.parent / 'v2' / 'report.md').exists()
    assert len(list((out.parent / 'v2' / 'runs').glob('*.json'))) == 3
