from pathlib import Path
import pytest
from pydantic import ValidationError
from src.common.schemas import IssueCase, Rubric, RubricSet
from src.common.selection import choose_issue
from mocks.tools import MockTools
def test_fixture():
    case=IssueCase.model_validate_json((Path(__file__).parents[1]/'fixtures/issue.json').read_text())
    assert case.issue_number == 1
def test_seed():
    assert choose_issue([3,1,2],42)==choose_issue([2,3,1,1],42)
def test_empty_candidates():
    with pytest.raises(ValueError): choose_issue([],42)
def test_tools_isolation():
    a,b=MockTools(),MockTools()
    assert a.edit_file('average.py','changed').ok
    assert 'changed' in a.git_diff().output
    assert 'changed' not in b.read_file('average.py').output
    assert not a.edit_file('../secret','x').ok
    assert not a.run_tests().ok
def test_rubrics():
    c=Rubric(criterion_id='a',description='empty',weight=100,acceptance='returns None',verification='test',mandatory=True)
    assert RubricSet(case_id='demo-1',rubric_id='r1',criteria=(c,),private_test_bundle_id='private',private_test_sha256='a'*64).criteria[0].weight==100
    with pytest.raises(ValidationError): RubricSet(case_id='demo-1',rubric_id='r1',criteria=(c.model_copy(update={'weight':90}),),private_test_bundle_id='private',private_test_sha256='a'*64)


def test_selection_contract():
    from src.common.schemas import SelectionResult
    case = IssueCase.model_validate_json((Path(__file__).parents[1]/'fixtures/issue.json').read_text())
    assert SelectionResult(status='selected', seed=42, eligible_issue_numbers=(1,), case=case).case == case
    assert SelectionResult(status='no_eligible_issue', seed=42, message='No matches').case is None
    with pytest.raises(ValidationError):
        SelectionResult(status='selected', seed=42, eligible_issue_numbers=(2,), case=case)
    with pytest.raises(ValidationError):
        SelectionResult(status='no_eligible_issue', seed=42)


def test_private_bundle():
    from src.common.schemas import PrivateTestBundle, PrivateTestFile
    bundle = PrivateTestBundle(case_id='demo-1', files=(PrivateTestFile(path='test_bug.py', content='assert True'),))
    assert len(bundle.digest()) == 64
    assert bundle.digest() == PrivateTestBundle.model_validate_json(bundle.model_dump_json()).digest()
    with pytest.raises(ValidationError):
        PrivateTestBundle(case_id='demo-1', files=(PrivateTestFile(path='../test.py', content='x'),))


def test_evaluation_gate():
    from src.common.schemas import EvaluationResult, Metrics
    data = dict(case_id='demo-1', architecture='workflow', rubric_id='r1', criteria=(), score=100,
                status='passed', reproduction_passed=False, no_new_regressions=True, security_passed=True,
                metrics=Metrics(latency_seconds=0, tool_calls=0))
    with pytest.raises(ValidationError):
        EvaluationResult(**data)


def test_config(monkeypatch):
    from src.common.config import DEFAULT_BUDGET, DEFAULT_SEED, get_llm_model
    assert DEFAULT_SEED == 42 and DEFAULT_BUDGET.max_tokens == 200000
    monkeypatch.setenv('LLM_MODEL', 'python')
    with pytest.raises(ValueError):
        get_llm_model()
    monkeypatch.setenv('LLM_MODEL', 'example-model')
    assert get_llm_model() == 'example-model'


def test_provider_config(monkeypatch):
    from src.common.config import (
        get_llm_provider,
        get_llm_identifier,
    )

    monkeypatch.setenv("LLM_PROVIDER", "google")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.8-flash")

    assert get_llm_provider() == "google"
    assert get_llm_identifier() == "google::gemini-3.8-flash"

    monkeypatch.setenv("LLM_PROVIDER", "gemini")

    assert get_llm_provider() == "google"

    monkeypatch.setenv("LLM_PROVIDER", "openai")

    assert get_llm_provider() == "openai"

    monkeypatch.setenv("LLM_PROVIDER", "provedor_inexistente")

    with pytest.raises(ValueError):
        get_llm_provider()