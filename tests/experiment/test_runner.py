from pathlib import Path

import pytest

from src.common.schemas import Budget, IssueCase, Metrics, ResolutionResult
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.store import ArtifactStore
from src.experiment.placeholders import FixtureEnvironmentManager
from src.experiment.runner import run_experiment
from tests.evaluation.fake_tools import make_patch
from tests.evaluation.test_generator import GOOD as GOOD_PROPOSAL, FixedProposer, variant

CASE = IssueCase.model_validate_json((Path(__file__).parents[2] / 'fixtures/issue.json').read_text())
ORIGINAL = 'def average(values):\n    return sum(values) / len(values)\n'
FIX = 'def average(values):\n    if not values:\n        return None\n    return sum(values) / len(values)\n'
BUDGET = Budget()


class PatchResolver:
    """Resolver falso: edita pelas ferramentas públicas e devolve o diff."""
    def __init__(self, arch, new=FIX, crash=False):
        self.arch, self.new, self.crash, self.calls, self.seen_tools = arch, new, crash, 0, None

    def resolve(self, case, tools, budget):
        self.calls += 1
        self.seen_tools = tools
        if self.crash:
            raise RuntimeError('quebrou')
        tools.edit_file('average.py', self.new)
        return ResolutionResult(case_id=case.case_id, architecture=self.arch, diagnosis='-',
                                patch=tools.git_diff().output, attempts=1, status='candidate',
                                metrics=Metrics(latency_seconds=1, tool_calls=2, input_tokens=100, output_tokens=10))


@pytest.fixture
def setup(tmp_path):
    env = FixtureEnvironmentManager(tmp_path / 'ws')
    evaluator = IssueEvaluator(ArtifactStore(tmp_path / 'private_eval'), FixedProposer(GOOD_PROPOSAL))
    resolvers = {'workflow': PatchResolver('workflow'),
                 'single_agent': PatchResolver('single_agent', 'def average(values):\n    return None\n'),
                 'multi_agent': PatchResolver('multi_agent', crash=True)}
    return env, evaluator, resolvers, tmp_path / 'results'


def test_runs_every_architecture_on_the_same_frozen_rubric(setup):
    env, evaluator, resolvers, out = setup
    runs = run_experiment([CASE], env, resolvers, evaluator, BUDGET, out, 'gemini-3.8-flash')
    status = {r.resolution.architecture: (r.resolution.status, r.evaluation.status) for r in runs}
    assert status == {'workflow': ('candidate', 'passed'), 'single_agent': ('candidate', 'failed'),
                      'multi_agent': ('failed', 'failed')}
    assert len({r.evaluation.rubric_id for r in runs}) == 1
    report = (out / 'report.md').read_text()
    assert '| demo-1 | passed (90) | failed (50) | failed (0) |' in report  # sem juiz: 10 pontos ficam em 0


def test_resolvers_only_get_public_tools(setup):
    env, evaluator, resolvers, out = setup
    run_experiment([CASE], env, resolvers, evaluator, BUDGET, out, 'm')
    tools = resolvers['workflow'].seen_tools
    assert not hasattr(tools, 'apply_patch') and not hasattr(tools, 'run_private_tests')


def test_workspaces_are_cleaned_up(setup):
    env, evaluator, resolvers, out = setup
    run_experiment([CASE], env, resolvers, evaluator, BUDGET, out, 'm')
    assert not any((env.root).iterdir())


def test_resumes_without_running_saved_architectures_again(setup):
    env, evaluator, resolvers, out = setup
    run_experiment([CASE], env, resolvers, evaluator, BUDGET, out, 'm')
    again = run_experiment([CASE], env, resolvers, evaluator, BUDGET, out, 'm')
    assert all(r.calls == 1 for r in resolvers.values()) and len(again) == 3


def test_invalid_case_is_skipped_before_any_architecture(setup, tmp_path):
    env, _, resolvers, out = setup
    evaluator = IssueEvaluator(ArtifactStore(tmp_path / 'other'),
                               FixedProposer(variant(reproduction_tests={'x::y': 'E'})), max_generation_attempts=1)
    assert run_experiment([CASE], env, resolvers, evaluator, BUDGET, out, 'm') == []
    assert all(r.calls == 0 for r in resolvers.values())
    assert 'fora do benchmark' in (out / 'report.md').read_text()


def test_slow_candidate_counts_as_budget_exceeded(setup):
    env, evaluator, _, out = setup

    class Slow(PatchResolver):
        def resolve(self, case, tools, budget):
            r = super().resolve(case, tools, budget)
            return r.model_copy(update={'metrics': r.metrics.model_copy(update={'latency_seconds': 999})})
    runs = run_experiment([CASE], env, {'workflow': Slow('workflow')}, evaluator, BUDGET, out, 'm')
    assert runs[0].resolution.status == 'budget_exceeded' and runs[0].evaluation.status == 'failed'


def test_report_counts_only_generations_of_the_experiment_cases(setup):
    env, evaluator, resolvers, out = setup
    other = CASE.model_copy(update={'case_id': 'outro-caso'})
    failing = IssueEvaluator(evaluator.store, FixedProposer(variant(reproduction_tests={'x::y': 'E'})),
                             max_generation_attempts=1)
    with pytest.raises(Exception):
        failing.generate(other, env.evaluation_tools(env.prepare(other, 'evaluation')))
    run_experiment([CASE], env, {'workflow': resolvers['workflow']}, evaluator, BUDGET, out, 'm')
    assert 'outro-caso' not in (out / 'report.md').read_text()
