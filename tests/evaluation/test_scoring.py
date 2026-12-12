import pytest

from src.common.schemas import CriterionResult, Rubric, RubricSet
from src.evaluation.scoring import ScoringError, decide_status, weighted_score


def rubric(cid, weight, verification='test', mandatory=True):
    return Rubric(criterion_id=cid, description=cid, weight=weight, acceptance='-',
                  verification=verification, mandatory=mandatory)


# rubrica do exemplo do guia do integrante 5 (seção 31)
RUBRICS = RubricSet(case_id='demo-1', rubric_id='r1', private_test_bundle_id='b', private_test_sha256='a' * 64,
                    criteria=(rubric('empty', 40), rubric('normal', 25), rubric('negative', 15, mandatory=False),
                              rubric('preserve', 10), rubric('diagnosis', 10, 'judge', mandatory=False)))
GATES = dict(reproduction_passed=True, no_new_regressions=True, security_passed=True)


def results(**scores):
    base = dict(empty=1.0, normal=1.0, negative=1.0, preserve=1.0, diagnosis=0.5)
    return tuple(CriterionResult(criterion_id=k, score=v, evidence='-') for k, v in {**base, **scores}.items())


def test_guide_example_scores_95_and_passes():
    assert weighted_score(RUBRICS, results()) == 95
    assert decide_status(RUBRICS, results(), **GATES) == 'passed'


def test_high_score_fails_when_mandatory_criterion_fails():
    r = results(preserve=0.0)
    assert weighted_score(RUBRICS, r) == 85
    assert decide_status(RUBRICS, r, **GATES) == 'failed'


def test_partial_score_on_mandatory_criterion_is_not_enough():
    assert decide_status(RUBRICS, results(normal=0.99), **GATES) == 'failed'


def test_optional_criteria_lower_score_but_do_not_block():
    r = results(negative=0.0, diagnosis=0.0)
    assert weighted_score(RUBRICS, r) == 75
    assert decide_status(RUBRICS, r, **GATES) == 'passed'


@pytest.mark.parametrize('gate', GATES)
def test_any_failed_gate_fails_even_with_perfect_score(gate):
    r = results(diagnosis=1.0)
    assert weighted_score(RUBRICS, r) == 100
    assert decide_status(RUBRICS, r, **{**GATES, gate: False}) == 'failed'


def test_float_noise_is_rounded():
    r = RubricSet(case_id='c', rubric_id='r', private_test_bundle_id='b', private_test_sha256='a' * 64,
                  criteria=(rubric('a', 33), rubric('b', 33, mandatory=False), rubric('c', 34, mandatory=False)))
    scores = tuple(CriterionResult(criterion_id=k, score=0.1, evidence='-') for k in 'abc')
    assert weighted_score(r, scores) == 10


@pytest.mark.parametrize('bad', [
    results()[:-1],                                                        # falta critério
    results() + (CriterionResult(criterion_id='extra', score=1, evidence='-'),),  # critério a mais
    results() + (results()[0],),                                           # critério duplicado
])
def test_results_must_match_rubric_exactly(bad):
    with pytest.raises(ScoringError):
        weighted_score(RUBRICS, bad)
    with pytest.raises(ScoringError):
        decide_status(RUBRICS, bad, **GATES)
