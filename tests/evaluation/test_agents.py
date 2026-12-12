"""Agentes LLM com modelo falso: testa o laço, a conversão e a integração, sem rede."""
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from src.common.schemas import CriterionResult, IssueCase, Metrics, ResolutionResult
from src.evaluation.agents import (TEST_PATH, CriterionDraft, GeminiJudge, GeminiProposer, JudgeVerdict,
                                   ProposalDraft, GeneratedTest, to_proposal, verdict_to_result)
from src.evaluation.evaluator import IssueEvaluator
from src.evaluation.generator import ProposalRejected
from src.evaluation.store import ArtifactStore
from tests.evaluation.fake_tools import FakeEvaluationTools, make_patch

CASE = IssueCase.model_validate_json((Path(__file__).parents[2] / 'fixtures/issue.json').read_text())
TEST_FILE = ('from average import average\n\n'
             'def test_empty_input():\n    assert average([]) is None\n\n'
             'def test_normal_average():\n    assert average([2, 4, 6]) == 4\n')
DRAFT = ProposalDraft(
    analysis='average divides by len(values); empty list raises ZeroDivisionError',
    criteria=[CriterionDraft(criterion_id='empty_input', description='Empty list returns None', weight=60,
                             acceptance='average([]) is None', verification='test', mandatory=True),
              CriterionDraft(criterion_id='normal_input', description='Mean preserved', weight=25,
                             acceptance='average([2,4,6]) == 4', verification='test', mandatory=True),
              CriterionDraft(criterion_id='diagnosis', description='Diagnosis names the division by zero',
                             weight=15, acceptance='mentions empty list division', verification='judge',
                             mandatory=False)],
    test_file=TEST_FILE,
    tests=[GeneratedTest(name='test_empty_input', criterion_id='empty_input', reproduces_bug=True,
                     expected_failure='ZeroDivisionError'),
           GeneratedTest(name='test_normal_average', criterion_id='normal_input', reproduces_bug=False)])


class FakeLLM:
    """Imita bind_tools/with_structured_output: primeiro pede read_file, depois responde."""
    def __init__(self, structured):
        self.structured, self.calls, self.seen = structured, 0, []

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema):
        outer = self

        class Runner:
            def invoke(self, messages, config=None):
                outer.seen.append(messages)
                return outer.structured
        return Runner()

    def invoke(self, messages, config=None):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(content='', tool_calls=[{'name': 'read_file', 'args': {'path': 'average.py'},
                                                      'id': 'c1'}])
        return AIMessage(content='done')


def test_to_proposal_builds_contract_objects():
    p = to_proposal(DRAFT)
    assert p.reproduction_tests == {f'{TEST_PATH}::test_empty_input': 'ZeroDivisionError'}
    assert p.criterion_tests == {'empty_input': (f'{TEST_PATH}::test_empty_input',),
                                 'normal_input': (f'{TEST_PATH}::test_normal_average',)}


@pytest.mark.parametrize('changes, reason', [
    ({'tests': [GeneratedTest(name='test_empty_input', criterion_id='empty_input', reproduces_bug=True)]},
     'expected_failure'),
    ({'tests': [GeneratedTest(name='test_missing', criterion_id='empty_input', reproduces_bug=True,
                          expected_failure='X')]}, 'não existem'),
    ({'criteria': [CriterionDraft(criterion_id='a', description='a', weight=0, acceptance='a',
                                  verification='test', mandatory=True)]}, 'fora do contrato'),
])
def test_to_proposal_rejects_with_feedback_message(changes, reason):
    with pytest.raises(ProposalRejected, match=reason):
        to_proposal(DRAFT.model_copy(update=changes))


def test_proposer_investigates_with_read_only_tools_and_freezes(tmp_path):
    llm = FakeLLM(DRAFT)
    proposer = GeminiProposer(llm=llm)
    store = ArtifactStore(tmp_path / 'private_eval')
    evaluator = IssueEvaluator(store, proposer)
    rubrics = evaluator.generate(CASE, FakeEvaluationTools(tmp_path / 'gen'))
    final_messages = llm.seen[0]
    assert any(getattr(m, 'tool_call_id', None) == 'c1' and 'def average' in m.content for m in final_messages)
    assert '<issue number="1">' in final_messages[1].content
    assert evaluator.last_generation.metrics.tool_calls >= 1 + 2  # read_file + validação
    assert store.load('demo-1').rubrics == rubrics


def test_feedback_reaches_the_prompt(tmp_path):
    llm = FakeLLM(DRAFT)
    GeminiProposer(llm=llm)(CASE, FakeEvaluationTools(tmp_path / 'w'), 'Tentativa 1 rejeitada: X')
    assert '<feedback>\nTentativa 1 rejeitada: X' in llm.seen[0][1].content


@pytest.mark.parametrize('grade, evidence, score', [(2, 'return None', 1.0), (1, 'x', 0.5), (2, '  ', 0.0),
                                                     (0, 'x', 0.0)])
def test_verdict_needs_evidence(grade, evidence, score):
    r = verdict_to_result('diagnosis', JudgeVerdict(reason='r', evidence=evidence, grade=grade))
    assert r.score == score


def _frozen_evaluator(tmp_path, judge):
    store = ArtifactStore(tmp_path / 'private_eval')
    IssueEvaluator(store, GeminiProposer(llm=FakeLLM(DRAFT))).generate(CASE, FakeEvaluationTools(tmp_path / 'gen'))
    return IssueEvaluator(store, judge=judge), store.load('demo-1').rubrics


def _result(new):
    old = 'def average(values):\n    return sum(values) / len(values)\n'
    return ResolutionResult(case_id='demo-1', architecture='single_agent', diagnosis='empty list divides by zero',
                            patch=make_patch('average.py', old, new), attempts=1, status='candidate',
                            metrics=Metrics(latency_seconds=1, tool_calls=1))


GOOD = 'def average(values):\n    if not values:\n        return None\n    return sum(values) / len(values)\n'


def test_judge_scores_qualitative_criterion_and_sees_no_architecture(tmp_path):
    llm = FakeLLM(JudgeVerdict(reason='names the cause', evidence='empty list divides by zero', grade=2))
    evaluator, rubrics = _frozen_evaluator(tmp_path, GeminiJudge(llm=llm))
    ev = evaluator.evaluate(CASE, rubrics, _result(GOOD), FakeEvaluationTools(tmp_path / 'ev'))
    assert ev.status == 'passed' and ev.score == 100
    prompt = llm.seen[0][1].content
    assert '<patch>' in prompt and 'single_agent' not in prompt


def test_judge_is_skipped_when_patch_does_not_apply(tmp_path):
    llm = FakeLLM(JudgeVerdict(reason='-', evidence='-', grade=2))
    evaluator, rubrics = _frozen_evaluator(tmp_path, GeminiJudge(llm=llm))
    bad = _result(GOOD).model_copy(update={'patch': 'not a diff'})
    assert evaluator.evaluate(CASE, rubrics, bad, FakeEvaluationTools(tmp_path / 'ev')).status == 'failed'
    assert llm.seen == []


def test_judge_answering_wrong_criterion_makes_evaluation_invalid(tmp_path):
    evaluator, rubrics = _frozen_evaluator(
        tmp_path, lambda case, c, r: CriterionResult(criterion_id='other', score=1, evidence='-'))
    ev = evaluator.evaluate(CASE, rubrics, _result(GOOD), FakeEvaluationTools(tmp_path / 'ev'))
    assert ev.status == 'invalid_evaluation'
