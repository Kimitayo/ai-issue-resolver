from pathlib import Path

import pytest

from src.common.schemas import (IssueCase, Metrics, PrivateTestFile, ResolutionResult,
                                Rubric, ToolResult)
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.generator import InvalidCaseError, Proposal
from src.evaluation.store import ArtifactStore
from tests.evaluation.fake_tools import FakeEvaluationTools, make_patch

CASE = IssueCase.model_validate_json((Path(__file__).parents[2] / 'fixtures/issue.json').read_text())
F = 'tests_private/test_average.py'
EMPTY, NORMAL = f'{F}::test_empty_input', f'{F}::test_normal_average'
TESTS_SRC = ('from average import average\n\n'
             'def test_empty_input():\n    assert average([]) is None\n\n'
             'def test_normal_average():\n    assert average([2, 4, 6]) == 4\n')


def crit(cid, weight, verification='test', mandatory=True):
    return Rubric(criterion_id=cid, description=cid, weight=weight, acceptance='-',
                  verification=verification, mandatory=mandatory)


GOOD = Proposal(
    criteria=(crit('empty_input', 50), crit('normal_input', 40), crit('diagnosis', 10, 'judge', False)),
    tests=(PrivateTestFile(path=F, content=TESTS_SRC),),
    criterion_tests={'empty_input': (EMPTY,), 'normal_input': (NORMAL,)},
    reproduction_tests={EMPTY: 'ZeroDivisionError'})


def variant(**changes):
    return GOOD.model_copy(update=changes)


class FixedProposer:
    """Devolve as propostas na ordem e guarda o feedback recebido."""
    def __init__(self, *proposals, edit=False):
        self.proposals, self.feedbacks, self.edit = list(proposals), [], edit

    def __call__(self, case, tools, feedback):
        self.feedbacks.append(feedback)
        if self.edit:
            tools.edit_file('average.py', '# mexi\n')
        return self.proposals[min(len(self.feedbacks), len(self.proposals)) - 1]


@pytest.fixture
def env(tmp_path):
    return ArtifactStore(tmp_path / 'private_eval'), FakeEvaluationTools(tmp_path / 'gen')


def generate(env, *proposals, **kw):
    store, tools = env
    evaluator = IssueEvaluator(store, FixedProposer(*proposals), **kw)
    return evaluator, evaluator.generate(CASE, tools)


def test_valid_proposal_is_frozen_on_first_attempt(env):
    evaluator, rubrics = generate(env, GOOD)
    frozen = env[0].load('demo-1')
    assert frozen.rubrics == rubrics and frozen.manifest.reproduction_tests == (EMPTY,)
    assert evaluator.last_generation.status == 'frozen' and evaluator.last_generation.attempts == 1


@pytest.mark.parametrize('bad, reason', [
    (variant(criteria=(crit('empty_input', 50), crit('normal_input', 30))), 'somar 100'),
    (variant(reproduction_tests={EMPTY: 'ZeroDivisionError', NORMAL: 'AssertionError'}), 'deveria falhar'),
    (variant(reproduction_tests={EMPTY: 'TypeError'}), 'outro motivo'),
    (variant(tests=(PrivateTestFile(path=F, content=TESTS_SRC.replace('from average', 'from averages')),)),
     'erro de coleta'),
    (variant(tests=(PrivateTestFile(path=F, content=TESTS_SRC.replace('== 4', '== 5')),)), 'preservação'),
    (variant(criterion_tests={'empty_input': (EMPTY,), 'normal_input': (f'{F}::test_typo',)}), 'não rodou'),
    (variant(tests=(PrivateTestFile(path='../escape.py', content='x'),)), 'inválido'),
])
def test_bad_proposal_is_rejected_then_retried_with_feedback(env, bad, reason):
    evaluator, rubrics = generate(env, bad, GOOD)
    proposer = evaluator.proposer
    assert proposer.feedbacks[0] is None and reason in proposer.feedbacks[1]
    assert evaluator.last_generation.attempts == 2 and len(evaluator.last_generation.failures) == 1
    assert rubrics == env[0].load('demo-1').rubrics


def test_exhausted_attempts_make_case_invalid_and_nothing_is_frozen(env):
    bad = variant(reproduction_tests={EMPTY: 'TypeError'})
    with pytest.raises(InvalidCaseError) as exc:
        generate(env, bad, max_generation_attempts=2)
    assert exc.value.report.status == 'invalid_case' and len(exc.value.report.failures) == 2
    assert not (env[0].root / 'demo-1').exists()


def test_generator_that_edits_workspace_invalidates_case(env):
    store, tools = env
    with pytest.raises(InvalidCaseError, match='editou'):
        IssueEvaluator(store, FixedProposer(GOOD, edit=True)).generate(CASE, tools)


def test_second_generate_reuses_frozen_rubrics(env):
    _, first = generate(env, GOOD)
    proposer = FixedProposer(variant(criteria=(crit('empty_input', 100),)))
    evaluator = IssueEvaluator(env[0], proposer)
    assert evaluator.generate(CASE, env[1]) == first
    assert proposer.feedbacks == [] and evaluator.last_generation.status == 'reused'


class FlakyPublicTools(FakeEvaluationTools):
    outputs = iter(['PASSED t.py::a\nPASSED t.py::b\n', 'PASSED t.py::a\nFAILED t.py::b - flaky\n'])

    def run_tests(self, target=None):
        return ToolResult(ok=False, output=next(self.outputs), exit_code=1)


def test_flaky_public_test_is_left_out_of_baseline(tmp_path):
    store = ArtifactStore(tmp_path / 'private_eval')
    evaluator = IssueEvaluator(store, FixedProposer(GOOD))
    evaluator.generate(CASE, FlakyPublicTools(tmp_path / 'gen'))
    assert store.load('demo-1').manifest.public_baseline == ('t.py::a',)


def test_requires_proposer(env):
    with pytest.raises(ValueError):
        IssueEvaluator(env[0]).generate(CASE, env[1])


def test_generated_rubrics_judge_good_and_bad_patches(tmp_path):
    """Ponta a ponta com a fixture: gerar, congelar, avaliar dois patches em workspaces novos."""
    store = ArtifactStore(tmp_path / 'private_eval')
    evaluator = IssueEvaluator(store, FixedProposer(GOOD))
    rubrics = evaluator.generate(CASE, FakeEvaluationTools(tmp_path / 'gen'))
    original = 'def average(values):\n    return sum(values) / len(values)\n'
    fixes = {'workflow': 'def average(values):\n    if not values:\n        return None\n'
                         '    return sum(values) / len(values)\n',
             'single_agent': 'def average(values):\n    return None\n'}
    statuses = {}
    for arch, new in fixes.items():
        result = ResolutionResult(case_id='demo-1', architecture=arch, diagnosis='-',
                                  patch=make_patch('average.py', original, new), attempts=1,
                                  status='candidate', metrics=Metrics(latency_seconds=1, tool_calls=1))
        statuses[arch] = evaluator.evaluate(CASE, rubrics, result, FakeEvaluationTools(tmp_path / arch)).status
    assert statuses == {'workflow': 'passed', 'single_agent': 'failed'}


def test_generation_outcome_is_recorded_for_the_report(env):
    from src.evaluation.generator import load_generation_reports
    generate(env, GOOD)
    store, tools = env
    with pytest.raises(InvalidCaseError):
        IssueEvaluator(store, FixedProposer(variant(reproduction_tests={EMPTY: 'TypeError'})),
                       max_generation_attempts=1).generate(CASE.model_copy(update={'case_id': 'demo-2'}), tools)
    assert [(r.case_id, r.status) for r in load_generation_reports(store)] == [('demo-1', 'frozen'),
                                                                                ('demo-2', 'invalid_case')]
