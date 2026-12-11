
"""
Testes de integração do Executor multiagente

Verifica
- Inicialização do Executor
- Integração com o Supervisor
- Execução dos especialistas
- Atualização do estado compartilhado
- Encerramento do grafo
- Validação do limite de recursão
"""

import pytest

from src.common.schemas import (
    IssueCase,
    Budget,
    ToolResult,
)
from src.architectures.multi_agent.executor import MultiAgentExecutor
from src.architectures.multi_agent.supervisor import SupervisorDecision


class FakeStructuredLLM:

    def invoke(self, messages):
        return {
            "next_agent": "implementer",
            "reasoning": "O diagnóstico apresenta evidências suficientes",
            "instruction": "Implemente a correção identificada",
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
            "findings": ["Problema identificado no código"],
            "diagnosis": "A função não trata listas vazias",
        }

    def implementer_node(state):
        execution_order.append("implementer")

        return {
            "plan": "Adicionar validação para listas vazias",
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
        "A função não trata listas vazias"
    )

    assert result["patch"] == "Patch de teste"
    assert result["attempts"] == 1
    assert result["test_results"][0].ok is True
    assert result["next_agent"] == "finish"


def test_executor_rejects_invalid_recursion_limit():

    with pytest.raises(ValueError):

        MultiAgentExecutor(
            llm=FakeLLM(),
            investigator_node=lambda state: {},
            implementer_node=lambda state: {},
            tester_node=lambda state: {},
            recursion_limit=0,
        )
