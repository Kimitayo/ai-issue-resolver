"""Offline demonstration for the trusted, synthetic average fixture."""

import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.architectures.single_agent import SingleAgentResolver
from src.architectures.workflow import WorkflowResolver
from src.common.config import DEFAULT_BUDGET
from src.common.schemas import IssueCase, PrivateTestBundle, PrivateTestFile
from src.experiment.placeholders import FixtureEnvironmentManager

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "issue.json"
DIAGNOSIS = "An empty sequence makes the denominator zero."
EDIT = {
    "path": "average.py",
    "content": "def average(values):\n    if not values:\n        return None\n    return sum(values) / len(values)\n",
}
SCOPE = {"eligible": True, "reason": "Ordinary behavior regression in average."}
PLAN = {"hypothesis": DIAGNOSIS, "queries": ["def average"], "files": ["average.py"]}
PROPOSAL = {"diagnosis": DIAGNOSIS, "edits": [EDIT]}
ACTIONS = [
    {"action": "read_file", "argument": "average.py", "rationale": "Inspect the known function."},
    {"action": "edit_file", "edits": [EDIT], "rationale": DIAGNOSIS},
    {"action": "run_tests", "rationale": "Check the default public suite."},
    {"action": "finish", "rationale": DIAGNOSIS},
]


class ScriptedModel:
    """Return known answers and synthetic usage through LangChain's runnable interface."""

    def __init__(self, answers):
        self.answers = iter(answers)

    def with_structured_output(self, schema, *, include_raw):
        def respond(_messages):
            return {
                "parsed": schema.model_validate(next(self.answers)),
                "raw": AIMessage(
                    content="", usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                ),
            }

        return RunnableLambda(respond)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    case = IssueCase.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
    suite = PrivateTestBundle(
        case_id=case.case_id,
        files=(PrivateTestFile(
            path="test_average.py",
            content=(
                "from average import average\n\n"
                "def test_empty():\n    assert average([]) is None\n\n"
                "def test_regular():\n    assert average([2, 4]) == 3\n"
            ),
        ),),
    )
    resolvers = {
        "workflow": WorkflowResolver(ScriptedModel([SCOPE, PLAN, PROPOSAL])),
        "single_agent": SingleAgentResolver(ScriptedModel([SCOPE, *ACTIONS])),
    }
    with TemporaryDirectory() as directory:
        manager = FixtureEnvironmentManager(Path(directory))
        evaluation = manager.prepare(case, "evaluation")
        try:
            baseline = manager.evaluation_tools(evaluation).run_private_tests(suite)
            if baseline.exit_code != 1 or "ZeroDivisionError" not in baseline.output:
                raise RuntimeError("Expected the original fixture to fail the empty-list test.")
        finally:
            manager.cleanup(evaluation)
        for name, resolver in resolvers.items():
            workspace = manager.prepare(case, name)
            try:
                resolution = resolver.resolve(case, manager.tools(workspace), DEFAULT_BUDGET)
            finally:
                manager.cleanup(workspace)
            evaluation = manager.prepare(case, "evaluation")
            try:
                tools = manager.evaluation_tools(evaluation)
                if resolution.status != "candidate" or not tools.apply_patch(resolution.patch).ok:
                    raise RuntimeError(f"{name} did not produce an applicable patch.")
                verification = tools.run_private_tests(suite)
                if not verification.ok:
                    raise RuntimeError(f"{name} did not pass the fixture checks.")
            finally:
                manager.cleanup(evaluation)
            print(json.dumps({
                "resolution": resolution.model_dump(),
                "independent_fixture_tests": verification.exit_code,
                "token_usage": "simulated",
            }, ensure_ascii=False))


if __name__ == "__main__":
    main()
