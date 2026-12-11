
"""
Testes de integracao do Executor multiagente

Verifica
- Inicializacao do Executor
- Integracao com o Supervisor
- Execucao dos especialistas
- Atualizacao do estado compartilhado
- Encerramento do grafo
- Validacao do limite de recursao
- Integracao do Investigator remoto via A2A
- Sincronizacao do orcamento remoto
"""

import pytest

from src.common.schemas import (
    IssueCase,
    Budget,
    ToolResult,
)

from src.architectures.multi_agent import executor as executor_module

from src.architectures.multi_agent.executor import (
    MultiAgentExecutor,
)

from src.architectures.multi_agent.supervisor import (
    SupervisorDecision,
)

from src.architectures.multi_agent import executor as executor_module

class FakeStructuredLLM:

    def invoke(self, messages):
        return {
            "next_agent": "implementer",
            "reasoning": "O diagnostico apresenta evidencias suficientes",
            "instruction": "Implemente a correcao identificada",
        }


class FakeLLM:

    def with_structured_output(self, schema):
        assert schema is SupervisorDecision
        return FakeStructuredLLM()


def create_test_case():
    return IssueCase(
        case_id="executor-test-001",
        repository="owner/repository",
        issue_number=1,
        title="Test issue",
        description="Issue para teste do Executor",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Teste automatizado",
    )


def test_executor_runs_complete_multi_agent_flow():

    execution_order = []

    def investigator_node(state):
        execution_order.append("investigator")

        return {
            "findings": ["Problema identificado no codigo"],
            "diagnosis": "A funcao nao trata listas vazias",
        }

    def implementer_node(state):
        execution_order.append("implementer")

        return {
            "plan": "Adicionar validacao para listas vazias",
            "patch": "Patch de teste",
            "modified_files": ["example.py"],
            "attempts": state["attempts"] + 1,
            "test_results": [],
        }

    def tester_node(state):
        execution_order.append("tester")

        return {
            "test_results": [
                ToolResult(
                    ok=True,
                    output="Testes aprovados",
                    exit_code=0,
                )
            ]
        }

    executor = MultiAgentExecutor(
        llm=FakeLLM(),
        investigator_node=investigator_node,
        implementer_node=implementer_node,
        tester_node=tester_node,
    )

    result = executor.execute(
        case=create_test_case(),
        budget=Budget(),
    )

    assert execution_order == [
        "investigator",
        "implementer",
        "tester",
    ]

    assert result["diagnosis"] == (
        "A funcao nao trata listas vazias"
    )

    assert result["patch"] == "Patch de teste"
    assert result["attempts"] == 1
    assert result["test_results"][0].ok is True
    assert result["next_agent"] == "finish"


def test_executor_uses_remote_investigator(monkeypatch):

    captured = {}

    # Substitui a fabrica A2A por uma implementacao controlada
    def fake_a2a_node(
        agent_url,
        workspace_id,
        controller,
        timeout_seconds=120,
    ):

        captured["agent_url"] = agent_url
        captured["workspace_id"] = workspace_id
        captured["controller"] = controller
        captured["timeout_seconds"] = timeout_seconds

        def remote_investigator(state):

            # Simula o consumo informado pelo servidor remoto
            controller.record_remote_usage(
                tool_calls=2,
                input_tokens=10,
                output_tokens=5,
            )

            return {
                "findings": [
                    "Evidencia encontrada pelo Investigator remoto"
                ],
                "diagnosis": "Causa identificada remotamente",
                "tool_calls_used": controller.snapshot().tool_calls,
                "last_error": None,
            }

        return remote_investigator

    monkeypatch.setattr(
        executor_module,
        "create_a2a_investigator_node",
        fake_a2a_node,
    )

    # Os outros dois especialistas permanecem locais
    def implementer_node(state):
        return {
            "plan": "Plano de correcao",
            "patch": "Patch produzido",
            "modified_files": ["example.py"],
            "attempts": state["attempts"] + 1,
            "test_results": [],
        }

    def tester_node(state):
        return {
            "test_results": [
                ToolResult(
                    ok=True,
                    output="Testes aprovados",
                    exit_code=0,
                )
            ]
        }

    executor = MultiAgentExecutor(
        llm=FakeLLM(),
        implementer_node=implementer_node,
        tester_node=tester_node,
        investigator_url="http://127.0.0.1:8101",
        workspace_id="workspace-001",
    )

    result = executor.execute(
        case=create_test_case(),
        budget=Budget(),
    )

    # Verifica a configuracao do agente remoto
    assert captured["agent_url"] == "http://127.0.0.1:8101"
    assert captured["workspace_id"] == "workspace-001"

    assert captured["controller"] is executor.budget_controller

    # Verifica se o diagnostico remoto chegou ao grafo
    assert result["diagnosis"] == "Causa identificada remotamente"

    assert (
        "Evidencia encontrada pelo Investigator remoto"
        in result["findings"]
    )

    # Verifica se o fluxo continuou pelos agentes locais
    assert result["patch"] == "Patch produzido"
    assert result["test_results"][0].ok is True
    assert result["next_agent"] == "finish"

    # Verifica a sincronizacao do orcamento global
    snapshot = executor.budget_snapshot

    assert snapshot is not None
    assert snapshot.tool_calls == 2
    assert snapshot.input_tokens == 10
    assert snapshot.output_tokens == 5

    assert result["tool_calls_used"] == 2


def test_executor_requires_workspace_id_with_remote_url():

    with pytest.raises(
        ValueError,
        match="devem ser fornecidos juntos",
    ):

        MultiAgentExecutor(
            llm=FakeLLM(),
            investigator_url="http://127.0.0.1:8101",
            implementer_node=lambda state: {},
            tester_node=lambda state: {},
        )


def test_executor_rejects_invalid_recursion_limit():

    with pytest.raises(ValueError):

        MultiAgentExecutor(
            llm=FakeLLM(),
            investigator_node=lambda state: {},
            implementer_node=lambda state: {},
            tester_node=lambda state: {},
            recursion_limit=0,
        )



def test_executor_uses_remote_investigator_when_configured(monkeypatch):
    """Verifica a configuração do Investigator remoto."""

    captured = {}

    def fake_remote_factory(
        agent_url,
        workspace_id,
        controller,
        timeout_seconds=120,
    ):
        captured["agent_url"] = agent_url
        captured["workspace_id"] = workspace_id
        captured["controller"] = controller
        captured["timeout_seconds"] = timeout_seconds

        def remote_node(state):

            # Simula o consumo informado pelo servidor remoto
            controller.record_remote_usage(
                tool_calls=2,
                input_tokens=100,
                output_tokens=50,
            )

            snapshot = controller.snapshot()

            agent_results = dict(state["agent_results"])
            agent_results["investigator"] = '{"status":"completed"}'

            return {
                "findings": ["Problema identificado remotamente"],
                "diagnosis": "A condição de validação está incorreta",
                "tool_calls_used": snapshot.tool_calls,
                "agent_results": agent_results,
            }

        return remote_node

    monkeypatch.setattr(
        executor_module,
        "create_a2a_investigator_node",
        fake_remote_factory,
    )

    def implementer_node(state):
        return {
            "plan": "Corrigir a condição de validação",
            "patch": "Patch de teste",
            "modified_files": ["validator.py"],
            "attempts": state["attempts"] + 1,
        }

    def tester_node(state):
        return {
            "test_results": [
                ToolResult(
                    ok=True,
                    output="Testes aprovados",
                    exit_code=0,
                )
            ]
        }

    executor = MultiAgentExecutor(
        llm=FakeLLM(),
        implementer_node=implementer_node,
        tester_node=tester_node,
        investigator_url="http://127.0.0.1:8101",
        workspace_id="workspace-001",
        investigator_timeout_seconds=30,
    )

    result = executor.execute(
        case=create_test_case(),
        budget=Budget(),
    )

    assert captured["agent_url"] == "http://127.0.0.1:8101"
    assert captured["workspace_id"] == "workspace-001"
    assert captured["controller"] is executor.budget_controller
    assert captured["timeout_seconds"] == 30

    assert result["diagnosis"] == (
        "A condição de validação está incorreta"
    )

    assert result["patch"] == "Patch de teste"
    assert result["test_results"][0].ok is True

    assert executor.budget_snapshot.tool_calls == 2
    assert executor.budget_snapshot.input_tokens == 100
    assert executor.budget_snapshot.output_tokens == 50


def test_executor_requires_url_and_workspace_together():

    with pytest.raises(ValueError, match="fornecidos juntos"):

        MultiAgentExecutor(
            llm=FakeLLM(),
            investigator_url="http://127.0.0.1:8101",
        )
