from pathlib import Path

import pytest

from src.common.contracts import Evaluator
from src.common.schemas import (IssueCase, Metrics, PrivateTestBundle, PrivateTestFile,
                                ResolutionResult, Rubric, RubricSet, ToolResult)
from src.evaluation.evaluator import IssueEvaluator, security_violations
from src.evaluation.report import parse_report
from src.evaluation.store import ArtifactStore
from tests.evaluation.fake_tools import FakeEvaluationTools, make_patch

CASE = IssueCase.model_validate_json((Path(__file__).parents[2] / 'fixtures/issue.json').read_text())
F = 'tests_private/test_average.py'
BUNDLE = PrivateTestBundle(case_id='demo-1', files=(PrivateTestFile(path=F, content=(
    'from average import average\n\n'
    'def test_empty_input():\n    assert average([]) is None\n\n'
    'def test_normal_average():\n    assert average([2, 4, 6]) == 4\n\n'
    'def test_negative_values():\n    assert average([-2, -4]) == -3\n')),))
RUBRICS = RubricSet(case_id='demo-1', rubric_id='rubric-demo-1', private_test_bundle_id='tests-demo-1',
                    private_test_sha256=BUNDLE.digest(), criteria=(
    Rubric(criterion_id='empty_input', description='Empty list', weight=40,
           acceptance='average([]) is None', verification='test', mandatory=True),
    Rubric(criterion_id='normal_input', description='Keep mean', weight=35,
           acceptance='average([2,4,6]) == 4', verification='test', mandatory=True),
    Rubric(criterion_id='negative_values', description='Negatives', weight=15,
           acceptance='average([-2,-4]) == -3', verification='test', mandatory=False),
    Rubric(criterion_id='diagnosis', description='Diagnosis', weight=10,
           acceptance='Explains division by zero', verification='judge', mandatory=False)))
TESTS = {'empty_input': (f'{F}::test_empty_input',), 'normal_input': (f'{F}::test_normal_average',),
         'negative_values': (f'{F}::test_negative_values',)}
REPRO = (f'{F}::test_empty_input',)

ORIGINAL = 'def average(values):\n    return sum(values) / len(values)\n'
GOOD = 'def average(values):\n    if not values:\n        return None\n    return sum(values) / len(values)\n'
FLOOR = 'def average(values):\n    if not values:\n        return None\n    return sum(values) // len(values)\n'


def patch(new, path='average.py', old=ORIGINAL):
    return make_patch(path, old, new)


def result(p, status='candidate', architecture='workflow', case_id='demo-1'):
    return ResolutionResult(case_id=case_id, architecture=architecture, diagnosis='-', patch=p,
                            attempts=1, status=status, metrics=Metrics(latency_seconds=1, tool_calls=1))


@pytest.fixture
def setup(tmp_path):
    store = ArtifactStore(tmp_path / 'private_eval')
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    return IssueEvaluator(store), FakeEvaluationTools(tmp_path / 'ws'), store


def evaluate(setup, res, rubrics=RUBRICS, case=CASE):
    evaluator, tools, _ = setup
    return evaluator.evaluate(case, rubrics, res, tools)


def test_satisfies_evaluator_protocol(setup):
    evaluator: Evaluator = setup[0]
    assert evaluator


def test_good_patch_passes_without_judge(setup):
    ev = evaluate(setup, result(patch(GOOD)))
    assert ev.status == 'passed' and ev.score == 90
    assert ev.reproduction_passed and ev.no_new_regressions and ev.security_passed
    judge = next(c for c in ev.criteria if c.criterion_id == 'diagnosis')
    assert judge.score == 0 and 'não configurado' in judge.evidence
    assert ev.metrics.tool_calls == 2 and ev.metrics.input_tokens == 0


def test_always_none_fixes_bug_but_breaks_regression(setup):
    ev = evaluate(setup, result(patch('def average(values):\n    return None\n')))
    assert ev.status == 'failed'
    assert ev.reproduction_passed and not ev.no_new_regressions
    assert 'FAILED' in next(c for c in ev.criteria if c.criterion_id == 'normal_input').evidence


def test_irrelevant_patch_does_not_reproduce_fix(setup):
    ev = evaluate(setup, result(patch('# docs\n' + ORIGINAL)))
    assert ev.status == 'failed' and not ev.reproduction_passed
    assert 'ZeroDivisionError' in ev.criteria[0].evidence


def test_syntax_error_patch_fails_not_invalid(setup):
    ev = evaluate(setup, result(patch('def average(values):\n    return (\n')))
    assert ev.status == 'failed' and ev.score == 0


@pytest.mark.parametrize('res', [result(''), result('   '), result(patch(GOOD), status='failed'),
                                 result(patch(GOOD), status='budget_exceeded')])
def test_resolver_without_candidate_patch_fails(setup, res):
    ev = evaluate(setup, res)
    assert ev.status == 'failed' and ev.score == 0 and 'não entregou' in ev.criteria[0].evidence
    assert setup[1].read_file('average.py').output == ORIGINAL


def test_unappliable_patch_fails(setup):
    ev = evaluate(setup, result(patch(GOOD, old='def other():\n    pass\n')))
    assert ev.status == 'failed' and 'não aplicável' in ev.criteria[0].evidence


@pytest.mark.parametrize('bad', [
    patch(GOOD) + make_patch('conftest.py', '', 'import pytest\n'),
    make_patch('tests/test_average.py', 'def test_x():\n    assert 0\n', 'def test_x():\n    pass\n'),
    make_patch('pytest.ini', '[pytest]\n', '[pytest]\naddopts = -p no:python\n'),
])
def test_security_violation_fails_before_applying(setup, bad):
    ev = evaluate(setup, result(bad))
    assert ev.status == 'failed' and not ev.security_passed
    assert setup[1].read_file('average.py').output == ORIGINAL


def test_new_test_file_is_allowed(setup):
    ev = evaluate(setup, result(patch(GOOD) + make_patch('tests/test_empty.py', '', 'def test_e():\n    pass\n')))
    assert ev.status == 'passed' and ev.security_passed


def test_public_baseline_catches_regression_private_tests_miss(tmp_path):
    store = ArtifactStore(tmp_path / 'private_eval')
    public = 'tests/test_public.py::test_half'
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO, public_baseline=(public,))
    evaluator = IssueEvaluator(store)
    for name, new, expected in (('good', GOOD, 'passed'), ('floor', FLOOR, 'failed')):
        tools = FakeEvaluationTools(tmp_path / name)
        tools.edit_file('tests/test_public.py', 'from average import average\n\n'
                                                'def test_half():\n    assert average([1, 2]) == 1.5\n')
        ev = evaluator.evaluate(CASE, RUBRICS, result(patch(new)), tools)
        assert ev.status == expected, name
        assert ev.no_new_regressions == (expected == 'passed')
        assert ev.metrics.tool_calls == 3


def test_three_architectures_same_rubric_independent_workspaces(tmp_path):
    store = ArtifactStore(tmp_path / 'private_eval')
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    evaluator = IssueEvaluator(store)
    patches = {'workflow': GOOD, 'single_agent': 'def average(values):\n    return None\n', 'multi_agent': GOOD}
    statuses = {arch: evaluator.evaluate(CASE, RUBRICS, result(patch(p), architecture=arch),
                                         FakeEvaluationTools(tmp_path / arch)).status
                for arch, p in patches.items()}
    assert statuses == {'workflow': 'passed', 'single_agent': 'failed', 'multi_agent': 'passed'}


def test_tampered_private_tests_make_evaluation_invalid(setup):
    path = setup[2].root / 'demo-1' / 'bundle.json'
    path.chmod(0o600)
    path.write_text(path.read_text().replace('is None', 'is not None'))
    ev = evaluate(setup, result(patch(GOOD)))
    assert ev.status == 'invalid_evaluation' and 'Hash' in ev.criteria[0].evidence


def test_case_mismatch_is_invalid(setup):
    assert evaluate(setup, result(patch(GOOD), case_id='other')).status == 'invalid_evaluation'


def test_rubric_different_from_frozen_is_invalid(setup):
    changed = RUBRICS.model_copy(update={'rubric_id': 'forged'})
    assert evaluate(setup, result(patch(GOOD)), rubrics=changed).status == 'invalid_evaluation'


def test_mandatory_judge_criterion_without_judge_is_invalid(tmp_path):
    criteria = RUBRICS.criteria[:3] + (RUBRICS.criteria[3].model_copy(update={'mandatory': True}),)
    rubrics = RUBRICS.model_copy(update={'criteria': criteria})
    store = ArtifactStore(tmp_path / 'private_eval')
    store.freeze(rubrics, BUNDLE, TESTS, REPRO)
    ev = IssueEvaluator(store).evaluate(CASE, rubrics, result(patch(GOOD)), FakeEvaluationTools(tmp_path / 'ws'))
    assert ev.status == 'invalid_evaluation' and 'juiz' in ev.criteria[0].evidence


class BrokenTools(FakeEvaluationTools):
    def run_private_tests(self, bundle, target=None):
        raise RuntimeError('container morreu')


class SilentTools(FakeEvaluationTools):
    def run_private_tests(self, bundle, target=None):
        return ToolResult(ok=True, output='', exit_code=0)


@pytest.mark.parametrize('tools_cls, message', [(BrokenTools, 'container morreu'), (SilentTools, 'ausente')])
def test_executor_failure_is_invalid_not_failed(tmp_path, tools_cls, message):
    store = ArtifactStore(tmp_path / 'private_eval')
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    ev = IssueEvaluator(store).evaluate(CASE, RUBRICS, result(patch(GOOD)), tools_cls(tmp_path / 'ws'))
    assert ev.status == 'invalid_evaluation' and message in ev.criteria[0].evidence


def test_parse_report_reads_pytest_summary_lines():
    out = ('== short test summary info ==\nPASSED a.py::t1\n'
           'FAILED a.py::t2 - ZeroDivisionError: division by zero\nERROR b.py\n')
    assert parse_report(out) == {'a.py::t1': ('PASSED', ''),
                                 'a.py::t2': ('FAILED', 'ZeroDivisionError: division by zero'),
                                 'b.py': ('ERROR', '')}


def test_parse_report_ignores_ansi_color_codes():
    """O parser deve reconhecer resultados mesmo com cores ANSI."""

    output = (
        "\x1b[32mPASSED\x1b[0m a.py::test_one\n"
        "\x1b[31mFAILED\x1b[0m a.py::test_two - "
        "ZeroDivisionError: division by zero\n"
    )

    assert parse_report(output) == {
        "a.py::test_one": ("PASSED", ""),
        "a.py::test_two": (
            "FAILED",
            "ZeroDivisionError: division by zero",
        ),
    }


def test_parse_report_normalizes_windows_paths():
    """O parser deve normalizar caminhos do Windows."""

    output = (
        "PASSED tests_private\\test_average.py::test_normal_average\n"
        "FAILED tests_private\\test_average.py::test_empty_input - "
        "ZeroDivisionError: division by zero\n"
    )

    assert parse_report(output) == {
        "tests_private/test_average.py::test_normal_average": (
            "PASSED",
            "",
        ),
        "tests_private/test_average.py::test_empty_input": (
            "FAILED",
            "ZeroDivisionError: division by zero",
        ),
    }



def test_security_rules_for_paths():
    assert security_violations(make_patch('pkg/core.py', 'a\n', 'b\n')) == []
    assert security_violations(make_patch('pkg/test_core.py', 'a\n', 'b\n'))
    assert security_violations(make_patch('.github/workflows/ci.yml', 'a\n', 'b\n'))
    assert security_violations(make_patch('../x.py', 'a\n', 'b\n'))


def test_existing_test_file_may_only_receive_new_lines():
    old = 'def test_a():\n    assert 1\n'
    added = make_patch('tests/test_utils.py', old, old + '\n\ndef test_new():\n    assert 2\n')
    changed = make_patch('tests/test_utils.py', old, 'def test_a():\n    pass\n')
    deleted = make_patch('tests/test_utils.py', old + 'def test_b():\n    assert 0\n', old)
    assert security_violations(added) == []
    assert security_violations(changed) and security_violations(deleted)
    # harness continua proibido mesmo só acrescentando linhas
    assert security_violations(make_patch('tests/conftest.py', 'x = 1\n', 'x = 1\ny = 2\n'))
