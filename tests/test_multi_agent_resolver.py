
"""
Testes automatizados do MultiAgentResolver

Verifica
- Implementacao do contrato Resolver
- Integracao com o MultiAgentExecutor
- Conversao do estado para ResolutionResult
- Consolidacao do diagnostico e das evidencias
- Registro dos resultados dos testes
- Tratamento de falhas e tentativas esgotadas
- Identificacao de orcamento excedido
- Registro das metricas
- Integracao com BudgetSnapshot
"""

import pytest

from src.common.schemas import (
    IssueCase,
    Budget,
    ToolResult,
)

from src.architectures.multi_agent import resolver as resolver_module
from src.architectures.multi_agent.resolver import MultiAgentResolver

from src.architectures.multi_agent.budget import BudgetSnapshot


def create_case():
    """Cria uma issue ficticia para os testes"""

    return IssueCase(
        case_id="case-001",
        repository="owner/repository",
        issue_number=10,
        title="Corrigir validacao",
        description="A validacao apresenta um erro",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Issue selecionada para avaliacao",
    )


def create_state(**overrides):
    """Cria um estado ficticio da arquitetura multiagente"""

    state = {
        "diagnosis": "A causa esta na funcao de validacao",
        "findings": [
            "Arquivo src/validator.py identificado",
            "Condicao incorreta encontrada",
        ],
        "patch": "diff --git a/src/validator.py",
        "modified_files": ["src/validator.py"],
        "attempts": 1,
        "tool_calls_used": 5,
        "test_results": [
            ToolResult(ok=True, output="2 passed"),
            ToolResult(
                ok=False,
                output="1 failed",
                error="AssertionError",
            ),
        ],
        "last_error": None,
    }

    state.update(overrides)
    return state


def execute_resolver(
    monkeypatch,
    state,
    budget=None,
    elapsed=1.5,
):
    """Executa o Resolver com um Executor ficticio"""

    executor_data = {}

    class FakeExecutor:

        def __init__(self, llm, tools, recursion_limit):
            executor_data["llm"] = llm
            executor_data["tools"] = tools
            executor_data["recursion_limit"] = recursion_limit
            self.budget_snapshot = None

        def execute(self, case, budget):
            executor_data["case"] = case
            executor_data["budget"] = budget
            return state

    monkeypatch.setattr(
        resolver_module,
        "MultiAgentExecutor",
        FakeExecutor,
    )

    timestamps = iter([10.0, 10.0 + elapsed])

    monkeypatch.setattr(
        resolver_module,
        "perf_counter",
        lambda: next(timestamps),
    )

    llm = object()
    tools = object()
    case = create_case()
    budget = budget or Budget()

    resolver = MultiAgentResolver(
        llm=llm,
        recursion_limit=37,
    )

    result = resolver.resolve(
        case=case,
        tools=tools,
        budget=budget,
    )

    return result, executor_data, case, budget


def test_resolver_returns_resolution_result(monkeypatch):
    result, _, case, _ = execute_resolver(
        monkeypatch,
        create_state(),
    )

    assert result.case_id == case.case_id
    assert result.architecture == "multi_agent"
    assert result.status == "candidate"
    assert result.patch != ""
    assert result.attempts == 1


def test_resolver_integrates_executor_dependencies(monkeypatch):
    llm = object()
    tools = object()
    state = create_state()
    executor_data = {}

    class FakeExecutor:

        def __init__(self, llm, tools, recursion_limit):
            executor_data["llm"] = llm
            executor_data["tools"] = tools
            executor_data["recursion_limit"] = recursion_limit

        def execute(self, case, budget):
            executor_data["case"] = case
            executor_data["budget"] = budget
            return state

    monkeypatch.setattr(
        resolver_module,
        "MultiAgentExecutor",
        FakeExecutor,
    )

    resolver = MultiAgentResolver(llm=llm, recursion_limit=25)
    case = create_case()
    budget = Budget()

    resolver.resolve(case, tools, budget)

    assert executor_data["llm"] is llm
    assert executor_data["tools"] is tools
    assert executor_data["recursion_limit"] == 25
    assert executor_data["case"] is case
    assert executor_data["budget"] is budget


def test_resolver_preserves_modified_files(monkeypatch):
    state = create_state(
        modified_files=[
            "src/validator.py",
            "src/tests.py",
            "src/validator.py",
        ]
    )

    result, _, _, _ = execute_resolver(monkeypatch, state)

    assert result.modified_files == (
        "src/validator.py",
        "src/tests.py",
    )


def test_resolver_consolidates_diagnosis_and_findings(monkeypatch):
    result, _, _, _ = execute_resolver(
        monkeypatch,
        create_state(),
    )

    assert "A causa esta na funcao de validacao" in result.diagnosis
    assert "Arquivo src/validator.py identificado" in result.diagnosis
    assert "Condicao incorreta encontrada" in result.diagnosis


def test_resolver_registers_public_test_results(monkeypatch):
    result, _, _, _ = execute_resolver(
        monkeypatch,
        create_state(),
    )

    assert "Relatorio dos testes publicos" in result.diagnosis
    assert "Teste 1: APROVADO" in result.diagnosis
    assert "Teste 2: REPROVADO" in result.diagnosis
    assert "AssertionError" in result.diagnosis


def test_resolver_returns_failed_without_patch(monkeypatch):
    state = create_state(
        patch="",
        attempts=1,
        last_error=None,
    )

    result, _, _, _ = execute_resolver(monkeypatch, state)

    assert result.status == "failed"
    assert result.patch == ""


def test_resolver_returns_candidate_after_attempts_exhausted(monkeypatch):
    state = create_state(
        patch="",
        attempts=3,
        last_error="A implementacao nao passou nos testes",
    )

    result, _, _, _ = execute_resolver(monkeypatch, state)

    assert result.status == "candidate"
    assert result.attempts == 3
    assert "A implementacao nao passou nos testes" in result.diagnosis


def test_resolver_identifies_exceeded_tool_budget(monkeypatch):
    state = create_state(tool_calls_used=3)
    budget = Budget(max_tool_calls=3)

    result, _, _, _ = execute_resolver(
        monkeypatch,
        state,
        budget=budget,
    )

    assert result.status == "budget_exceeded"


def test_resolver_records_execution_metrics(monkeypatch):
    result, _, _, _ = execute_resolver(
        monkeypatch,
        create_state(),
        elapsed=2.5,
    )

    assert result.metrics.latency_seconds == pytest.approx(2.5)
    assert result.metrics.tool_calls == 5
    assert result.metrics.input_tokens is None
    assert result.metrics.output_tokens is None


def test_resolver_handles_empty_diagnosis(monkeypatch):
    state = create_state(
        diagnosis="",
        findings=[],
        test_results=[],
    )

    result, _, _, _ = execute_resolver(monkeypatch, state)

    assert (
        result.diagnosis
        == "A arquitetura multiagente nao produziu um diagnostico"
    )


def test_resolver_rejects_invalid_recursion_limit():
    with pytest.raises(ValueError):
        MultiAgentResolver(
            llm=object(),
            recursion_limit=0,
        )


# ============================================================
# TESTES DE INTEGRACAO COM BUDGET SNAPSHOT
# ============================================================

def test_resolver_uses_budget_snapshot(monkeypatch):
    """Verifica se o Resolver recupera as metricas centralizadas"""

    snapshot = BudgetSnapshot(
        attempts=2,
        tool_calls=8,
        input_tokens=1200,
        output_tokens=300,
        elapsed_seconds=4.25,
        exhausted_reason=None,
    )

    class FakeExecutor:

        def __init__(self, llm, tools, recursion_limit):
            self.budget_snapshot = None

        def execute(self, case, budget):
            self.budget_snapshot = snapshot
            return create_state()

    monkeypatch.setattr(
        resolver_module,
        "MultiAgentExecutor",
        FakeExecutor,
    )

    resolver = MultiAgentResolver(llm=object())

    result = resolver.resolve(
        case=create_case(),
        tools=object(),
        budget=Budget(),
    )

    assert result.attempts == 2
    assert result.metrics.input_tokens == 1200
    assert result.metrics.output_tokens == 300
    assert result.metrics.latency_seconds == 4.25
    assert result.metrics.tool_calls == 8


def test_resolver_identifies_token_budget_exceeded(monkeypatch):
    """Verifica o encerramento por esgotamento de tokens"""

    snapshot = BudgetSnapshot(
        attempts=1,
        tool_calls=5,
        input_tokens=30000,
        output_tokens=10000,
        elapsed_seconds=10,
        exhausted_reason="max_tokens",
    )

    class FakeExecutor:

        def __init__(self, llm, tools, recursion_limit):
            self.budget_snapshot = None

        def execute(self, case, budget):
            self.budget_snapshot = snapshot
            return create_state()

    monkeypatch.setattr(
        resolver_module,
        "MultiAgentExecutor",
        FakeExecutor,
    )

    resolver = MultiAgentResolver(llm=object())

    result = resolver.resolve(
        case=create_case(),
        tools=object(),
        budget=Budget(),
    )

    assert result.status == "budget_exceeded"
    assert "max_tokens" in result.diagnosis
    assert result.metrics.input_tokens == 30000
    assert result.metrics.output_tokens == 10000



def test_resolver_forwards_remote_investigator_configuration(monkeypatch):
    """Verifica se o Resolver encaminha a configuração A2A."""

    captured = {}

    class FakeExecutor:

        def __init__(
            self,
            llm,
            tools,
            recursion_limit,
            investigator_url,
            workspace_id,
            investigator_timeout_seconds,
        ):
            captured["llm"] = llm
            captured["tools"] = tools
            captured["recursion_limit"] = recursion_limit
            captured["investigator_url"] = investigator_url
            captured["workspace_id"] = workspace_id
            captured["timeout"] = investigator_timeout_seconds

            self.budget_snapshot = None

        def execute(self, case, budget):
            return create_state()

    monkeypatch.setattr(
        resolver_module,
        "MultiAgentExecutor",
        FakeExecutor,
    )

    resolver = MultiAgentResolver(
        llm=object(),
        recursion_limit=35,
        investigator_url="http://127.0.0.1:8101",
        workspace_id="workspace-001",
        investigator_timeout_seconds=45,
    )

    case = create_case()
    tools = object()
    budget = Budget()

    resolver.resolve(case, tools, budget)

    assert captured["llm"] is resolver.llm
    assert captured["tools"] is tools
    assert captured["recursion_limit"] == 35

    assert captured["investigator_url"] == (
        "http://127.0.0.1:8101"
    )

    assert captured["workspace_id"] == "workspace-001"
    assert captured["timeout"] == 45


def test_resolver_requires_url_and_workspace_together():

    with pytest.raises(ValueError, match="informados juntos"):

        MultiAgentResolver(
            llm=object(),
            investigator_url="http://127.0.0.1:8101",
        )
