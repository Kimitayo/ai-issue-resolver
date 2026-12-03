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
    assert RubricSet(case_id='demo-1',rubric_id='r1',criteria=(c,),private_test_bundle_id='private').criteria[0].weight==100
    with pytest.raises(ValidationError): RubricSet(case_id='demo-1',rubric_id='r1',criteria=(c.model_copy(update={'weight':90}),),private_test_bundle_id='private')
