"""Fixed resolution graph with a test-driven revision edge."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import Field

from src.architectures.resolution import (
    MAX_EDITS, MAX_SOURCE, BudgetExceeded, Edit, ModelOutput, ResolutionFailed, Run,
    observation, public_verification_complete,
)
from src.common.contracts import WorkspaceTools
from src.common.schemas import Budget, IssueCase, ResolutionResult


class Plan(ModelOutput):
    hypothesis: str
    queries: list[str] = Field(max_length=3)
    files: list[str] = Field(max_length=MAX_EDITS)


class Proposal(ModelOutput):
    diagnosis: str
    edits: list[Edit] = Field(max_length=MAX_EDITS, description="Empty if the evidence is insufficient.")


class WorkflowState(TypedDict, total=False):
    inventory: dict
    baseline: dict
    plan: Plan
    sources: dict[str, dict]
    proposal: Proposal
    feedback: dict
    accepted: bool


class WorkflowResolver:
    def __init__(self, llm=None):
        self.llm = llm

    def resolve(self, case: IssueCase, tools: WorkspaceTools, budget: Budget) -> ResolutionResult:
        run = Run(case, tools, budget, "workflow", self.llm)

        def inventory(state: WorkflowState) -> dict:
            run.phase("inventory")
            files = run.list_files()
            if not files.ok:
                raise ResolutionFailed("Could not list workspace files.")
            return {"inventory": observation(files), "baseline": observation(run.run_tests())}

        def plan(state: WorkflowState) -> dict:
            return {"plan": run.ask(
                Plan,
                "Plan an investigation using short literal queries and exact repository-relative paths. "
                "State a hypothesis. Select only relevant paths.",
                {"inventory": state["inventory"], "baseline": state["baseline"]},
            )}

        def investigate(state: WorkflowState) -> dict:
            run.phase("investigate")
            plan = state["plan"]
            paths = dict.fromkeys(plan.files)
            for query in dict.fromkeys(plan.queries):
                result = run.search_code(query)
                if result.ok:
                    for path in result.output.splitlines()[:MAX_EDITS]:
                        paths.setdefault(path, None)
            sources = {}
            for path in list(paths)[:MAX_EDITS]:
                source = run.read_file(path)
                if source.ok:
                    sources[path] = observation(source, MAX_SOURCE)
            if not sources:
                raise ResolutionFailed("Could not locate readable source for the issue.")
            return {"sources": sources}

        def propose(state: WorkflowState) -> dict:
            return {"proposal": run.ask(
                Proposal,
                "Diagnose the source of the bug using the plan and files. Propose the smallest complete "
                "source edits. If an edit or verification failed, reflect on that feedback and revise "
                "the current source. Use only the exact paths read from the workspace.",
                {"plan": state["plan"].model_dump(), "sources": state["sources"],
                 "baseline": state["baseline"], "previous_failure": state.get("feedback")},
            )}

        def apply(state: WorkflowState) -> dict:
            run.phase("apply")
            proposal = state["proposal"]
            run.diagnosis = proposal.diagnosis[:2_000]
            if not proposal.edits:
                raise ResolutionFailed("Model did not propose a source edit.")
            before = run.attempts
            result = run.apply_edits(proposal.edits)
            if not result.ok and before == run.attempts:
                raise ResolutionFailed(result.error or "Invalid source edit.")
            return {"accepted": result.ok, "feedback": observation(result)}

        def route_after_edit(state: WorkflowState) -> str:
            if state["accepted"]:
                return "verify"
            if run.attempts >= budget.max_attempts:
                raise BudgetExceeded("Patch-attempt budget exhausted while applying source edits.")
            return "investigate"

        def verify(state: WorkflowState) -> dict:
            run.phase("verify")
            result = run.run_tests()
            return {"accepted": public_verification_complete(result),
                    "feedback": observation(result)}

        def route_after_verification(state: WorkflowState) -> str:
            if state["accepted"]:
                return "finalize"
            if run.attempts >= budget.max_attempts:
                raise BudgetExceeded("Patch-attempt budget exhausted without passing public tests.")
            return "investigate"

        def finalize(state: WorkflowState) -> dict:
            run.phase("finalize")
            run.finalize()
            return {}

        graph = StateGraph(WorkflowState)
        graph.add_node("inventory", inventory)
        graph.add_node("plan", plan)
        graph.add_node("investigate", investigate)
        graph.add_node("propose", propose)
        graph.add_node("apply", apply)
        graph.add_node("verify", verify)
        graph.add_node("finalize", finalize)
        graph.add_edge(START, "inventory")
        graph.add_edge("inventory", "plan")
        graph.add_edge("plan", "investigate")
        graph.add_edge("investigate", "propose")
        graph.add_edge("propose", "apply")
        graph.add_conditional_edges("apply", route_after_edit, ["verify", "investigate"])
        graph.add_conditional_edges("verify", route_after_verification, ["investigate", "finalize"])
        graph.add_edge("finalize", END)
        compiled = graph.compile()
        return run.execute(lambda: compiled.invoke({}, {"recursion_limit": 8 + 4 * budget.max_attempts}))
