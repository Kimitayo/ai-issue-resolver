"""Adaptive graph in which one model selects the next workspace action."""

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import Field

from src.architectures.resolution import (
    MAX_EDITS, MAX_OBSERVATION, MAX_SOURCE, BudgetExceeded, Edit, ModelOutput, ResolutionFailed, Run,
    observation,
)
from src.common.contracts import WorkspaceTools
from src.common.schemas import Budget, IssueCase, ResolutionResult, ToolResult


class Action(ModelOutput):
    action: Literal[
        "list_files", "search_code", "read_file", "edit_file", "run_tests", "git_diff",
        "finish", "give_up",
    ]
    rationale: str = Field(description="Brief plan, diagnosis or reflection on the latest evidence.")
    argument: str = Field(default="", description="Tool argument when applicable.")
    edits: list[Edit] = Field(default_factory=list, max_length=MAX_EDITS)


class AgentState(TypedDict, total=False):
    choice: Action
    history: list[dict]
    done: bool


INSTRUCTIONS = """Choose one next action based on the observations. Explain its purpose briefly.
list_files and git_diff take no argument; search_code takes a literal query; read_file takes a
relative path; edit_file takes one or more edits with full replacement contents for source files
you have read; run_tests takes a relative pytest selector or an empty argument for the default
suite. Use test results to reflect and revise your plan. Finish only after preparing a complete
patch, with the diagnosis as rationale. If no patch is possible, give_up with a reason."""


class SingleAgentResolver:
    def __init__(self, llm=None):
        self.llm = llm

    def resolve(self, case: IssueCase, tools: WorkspaceTools, budget: Budget) -> ResolutionResult:
        run = Run(case, tools, budget, "single_agent", self.llm)
        max_decisions = budget.max_tool_calls + 2
        decisions = 0

        def decide(state: AgentState) -> dict:
            nonlocal decisions
            if decisions >= max_decisions:
                raise BudgetExceeded("Agent decision limit exhausted.")
            decisions += 1
            choice = run.ask(Action, INSTRUCTIONS, {
                "observations": state.get("history", []),
                "attempts_remaining": budget.max_attempts - run.attempts,
                "tool_calls_remaining": budget.max_tool_calls - run.tool_calls,
            })
            return {"choice": choice}

        def dispatch(choice: Action) -> ToolResult:
            match choice.action:
                case "list_files":
                    return run.list_files()
                case "search_code":
                    return run.search_code(choice.argument)
                case "read_file":
                    return run.read_file(choice.argument)
                case "edit_file":
                    return run.apply_edits(choice.edits)
                case "run_tests":
                    return run.run_tests(choice.argument or None)
                case "git_diff":
                    return run.git_diff()
                case _:
                    raise ResolutionFailed("Unexpected workspace action.")

        def act(state: AgentState) -> dict:
            choice = state["choice"]
            run.phase(choice.action)
            if choice.action == "give_up":
                run.diagnosis = choice.rationale[:2_000]
                raise ResolutionFailed("Agent ended without a candidate.")
            if choice.action == "finish":
                run.diagnosis = choice.rationale[:2_000]
                # Even when the model attempts to stop early, test evidence governs the result.
                if not run.last_edit_complete:
                    result = ToolResult(ok=False, error="No complete source edit to evaluate.")
                else:
                    result = run.finalize()
                    if result is None:
                        return {"done": True}
            else:
                result = dispatch(choice)
            limit = MAX_SOURCE if choice.action == "read_file" else MAX_OBSERVATION
            history = state.get("history", [])
            entry = {"action": choice.action, "argument": choice.argument[:512],
                     "rationale": choice.rationale[:1_000], "result": observation(result, limit)}
            return {"history": [*history[-5:], entry]}

        graph = StateGraph(AgentState)
        graph.add_node("decide", decide)
        graph.add_node("act", act)
        graph.add_edge(START, "decide")
        graph.add_edge("decide", "act")
        graph.add_conditional_edges(
            "act", lambda state: END if state.get("done") else "decide",
            [END, "decide"],
        )
        compiled = graph.compile()
        return run.execute(lambda: compiled.invoke({}, {"recursion_limit": 2 * max_decisions + 2}))
