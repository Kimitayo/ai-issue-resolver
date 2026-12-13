from threading import Event
from types import SimpleNamespace

import pytest

from mocks.tools import MockTools
from src.architectures.demo import ACTIONS, EDIT, FIXTURE, PLAN, PROPOSAL, SCOPE, ScriptedModel
from src.architectures.resolution import Run, changed_paths
from src.architectures.single_agent import SingleAgentResolver
from src.architectures.workflow import WorkflowResolver
from src.common.schemas import Budget, IssueCase, ToolResult


class Workspace(MockTools):
    def __init__(self, *exit_codes):
        super().__init__()
        self.actions = []
        self.exit_codes = iter(exit_codes)

    def list_files(self):
        self.actions.append("list_files")
        return super().list_files()

    def search_code(self, query):
        self.actions.append(("search_code", query))
        return super().search_code(query)

    def read_file(self, path):
        self.actions.append(("read_file", path))
        return super().read_file(path)

    def edit_file(self, path, content):
        self.actions.append(("edit_file", path))
        return super().edit_file(path, content)

    def run_tests(self, target=None):
        self.actions.append(("run_tests", target))
        code = next(self.exit_codes, 0)
        return ToolResult(ok=code == 0, exit_code=code, output=f"pytest exit: {code}")

    def git_diff(self):
        self.actions.append("git_diff")
        return super().git_diff()


@pytest.fixture
def case():
    return IssueCase.model_validate_json(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize(("resolver", "answers", "first", "calls"), [
    (WorkflowResolver, [SCOPE, PLAN, PROPOSAL], "list_files", 7),
    (SingleAgentResolver, [SCOPE, *ACTIONS], ("read_file", "average.py"), 4),
])
def test_contract_and_distinct_execution_paths(case, resolver, answers, first, calls, caplog):
    caplog.set_level("INFO", logger="src.architectures.resolution")
    tools = Workspace()
    result = resolver(ScriptedModel(answers)).resolve(case, tools, Budget(max_tool_calls=calls))
    assert result.status == "candidate", result.diagnosis
    assert result.modified_files == ("average.py",)
    assert "return None" in result.patch
    assert result.attempts == 1
    assert result.metrics.tool_calls == calls == len(tools.actions)
    assert result.metrics.input_tokens == 10 * len(answers)
    assert result.metrics.output_tokens == 5 * len(answers)
    assert result.metrics.cost_usd is None
    assert tools.actions[0] == first
    assert tools.actions[-1] == "git_diff"
    assert "resolver done" in caplog.text
    assert "return None" not in caplog.text


def test_fixed_workflow_revises_after_failed_tests(case):
    tools = Workspace(1, 1, 0)
    result = WorkflowResolver(ScriptedModel([SCOPE, PLAN, PROPOSAL, PROPOSAL])).resolve(
        case, tools, Budget(max_attempts=2),
    )
    assert result.status == "candidate", result.diagnosis
    assert result.attempts == 2
    assert tools.actions.count(("read_file", "average.py")) == 2
    assert tools.actions.count(("run_tests", None)) == 3


def test_agent_can_revise_after_trying_to_finish(case):
    tools = Workspace(1, 0)
    answers = [SCOPE, ACTIONS[0], ACTIONS[1], ACTIONS[3], ACTIONS[1], ACTIONS[3]]
    result = SingleAgentResolver(ScriptedModel(answers)).resolve(case, tools, Budget(max_attempts=2))
    assert result.status == "candidate", result.diagnosis
    assert result.attempts == 2
    assert tools.actions == [
        ("read_file", "average.py"), ("edit_file", "average.py"), ("run_tests", None),
        ("edit_file", "average.py"), ("run_tests", None), "git_diff",
    ]


def test_targeted_success_does_not_replace_default_suite(case):
    tools = Workspace(0, 1)
    target = {**ACTIONS[2], "argument": "tests/test_average.py::test_empty"}
    result = SingleAgentResolver(ScriptedModel([SCOPE, *ACTIONS[:2], target, ACTIONS[3]])).resolve(
        case, tools, Budget(max_attempts=1),
    )
    assert result.status == "budget_exceeded"
    assert not result.patch
    assert tools.actions[-2:] == [("run_tests", target["argument"]), ("run_tests", None)]


def test_no_public_tests_is_disclosed_for_independent_evaluation(case):
    tools = Workspace(5)
    result = SingleAgentResolver(ScriptedModel([SCOPE, *ACTIONS])).resolve(case, tools, Budget())
    assert result.status == "candidate"
    assert "collected no tests" in result.diagnosis


def test_real_test_evidence_is_required_and_mock_is_not_a_pass(case):
    result = WorkflowResolver(ScriptedModel([SCOPE, PLAN, PROPOSAL])).resolve(
        case, MockTools(), Budget(max_attempts=1),
    )
    assert result.status == "budget_exceeded"
    assert not result.patch


@pytest.mark.parametrize("resolver", [WorkflowResolver, SingleAgentResolver])
def test_scope_is_checked_before_workspace_access(case, resolver):
    tools = Workspace()
    result = resolver(ScriptedModel([{"eligible": False, "reason": "Out of scope"}])).resolve(
        case, tools, Budget(),
    )
    assert result.status == "failed"
    assert tools.actions == []


def test_rejected_actions_never_reach_workspace(case):
    tools = Workspace()
    answers = [
        SCOPE,
        {**ACTIONS[0], "argument": "../average.py"},
        {**ACTIONS[1], "edits": [{**EDIT, "path": "conftest.py"}]},
        {**ACTIONS[2], "argument": "-p invalid"},
        {"action": "give_up", "rationale": "No allowed actions."},
    ]
    result = SingleAgentResolver(ScriptedModel(answers)).resolve(case, tools, Budget())
    assert result.status == "failed"
    assert result.attempts == result.metrics.tool_calls == 0
    assert tools.actions == []


def test_tool_limit_stops_before_next_action(case):
    tools = Workspace()
    result = SingleAgentResolver(ScriptedModel([SCOPE, *ACTIONS])).resolve(
        case, tools, Budget(max_tool_calls=2),
    )
    assert result.status == "budget_exceeded"
    assert result.metrics.tool_calls == 2
    assert tools.actions[-1] == ("edit_file", "average.py")


@pytest.mark.parametrize(("max_tokens", "input_tokens"), [(14, 10), (15, 10)])
def test_tokens_halt_further_model_work(case, max_tokens, input_tokens):
    tools = Workspace()
    result = WorkflowResolver(ScriptedModel([SCOPE])).resolve(case, tools, Budget(max_tokens=max_tokens))
    assert result.status == "budget_exceeded"
    assert result.metrics.input_tokens == input_tokens
    assert result.metrics.output_tokens == 5
    assert "search_code" not in str(tools.actions)


def test_missing_usage_is_unknown_and_stops_resolution(case):
    class Model:
        def with_structured_output(self, schema, *, include_raw):
            return SimpleNamespace(invoke=lambda _: {"parsed": schema.model_validate(SCOPE), "raw": None})

    tools = Workspace()
    result = SingleAgentResolver(Model()).resolve(case, tools, Budget())
    assert result.status == "failed"
    assert result.metrics.input_tokens is result.metrics.output_tokens is None
    assert tools.actions == []


def test_model_timeout_does_not_block_workspace_or_publish_candidate(case):
    release = Event()

    class Model:
        def with_structured_output(self, schema, *, include_raw):
            return SimpleNamespace(invoke=lambda _: release.wait(5))

    tools = Workspace()
    try:
        run = Run(case, tools, Budget(max_seconds=1), "workflow", Model())
        result = run.execute(lambda: pytest.fail("Graph should never start"))
        assert result.status == "budget_exceeded"
        assert result.metrics.latency_seconds < 4
        assert tools.actions == []
    finally:
        release.set()


def test_diff_hunk_cannot_invent_changed_paths():
    patch = "--- a/average.py\n+++ b/average.py\n@@ -1 +1 @@\n---- a/a.py\n+++ b/fake.py\n"
    assert changed_paths(patch) == ("average.py",)
