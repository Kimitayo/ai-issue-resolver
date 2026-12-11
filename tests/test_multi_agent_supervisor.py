
"""
Testes automatizados do Supervisor multiagente

Verifica
- Encaminhamento para investigação
- Encaminhamento para testes
- Encerramento após testes aprovados
- Encerramento após tentativas esgotadas
- Encerramento por orçamento esgotado
- Decisões produzidas pelo modelo
- Validação das respostas estruturadas
- Tratamento de respostas inválidas
"""

import pytest

from src.common.schemas import IssueCase, Budget, ToolResult
from src.architectures.multi_agent.state import create_initial_state
from src.architectures.multi_agent.supervisor import (
    SupervisorDecision,
    create_supervisor_node,
)


class FakeStructuredLLM:
    """Simula a resposta estruturada do modelo"""

    def __init__(self, response):
        self.response = response
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return self.response


class FakeLLM:
    """Simula o modelo de linguagem"""

    def __init__(self, response):
        self.structured = FakeStructuredLLM(response)
        self.schema = None

    def with_structured_output(self, schema):
        self.schema = schema
        return self.structured


def create_test_state():
    """Cria um estado inicial para os testes"""

    case = IssueCase(
        case_id="test-001",
        repository="owner/repository",
        issue_number=1,
        title="Test issue",
        description="Issue para testes do Supervisor",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Teste automatizado",
    )

    return create_initial_state(case, Budget())


def test_supervisor_requests_investigation_without_diagnosis():
    """Verifica se o Supervisor solicita investigação sem diagnóstico"""

    llm = FakeLLM({})
    supervisor = create_supervisor_node(llm)

    state = create_test_state()

    result = supervisor(state)

    assert result["next_agent"] == "investigator"
    assert result["supervisor_reasoning"]
    assert result["agent_instruction"]
    assert len(llm.structured.calls) == 0


def test_supervisor_sends_untested_patch_to_tester():
    """Verifica se um patch ainda não testado é encaminhado ao testador"""

    llm = FakeLLM({})
    supervisor = create_supervisor_node(llm)

    state = create_test_state()
    state["diagnosis"] = "Causa identificada"
    state["patch"] = "Patch de teste"
    state["modified_files"] = ["example.py"]

    result = supervisor(state)

    assert result["next_agent"] == "tester"
    assert len(llm.structured.calls) == 0


def test_supervisor_finishes_after_successful_tests():
    """Verifica se o Supervisor encerra após testes aprovados"""

    llm = FakeLLM({})
    supervisor = create_supervisor_node(llm)

    state = create_test_state()
    state["diagnosis"] = "Causa identificada"
    state["patch"] = "Patch de teste"
    state["test_results"] = [
        ToolResult(
            ok=True,
            output="Testes aprovados",
            exit_code=0,
        )
    ]

    result = supervisor(state)

    assert result["next_agent"] == "finish"
    assert len(llm.structured.calls) == 0


def test_supervisor_finishes_after_attempts_are_exhausted():
    """Verifica se o Supervisor encerra após três tentativas"""

    llm = FakeLLM({})
    supervisor = create_supervisor_node(llm)

    state = create_test_state()
    state["diagnosis"] = "Causa identificada"
    state["patch"] = "Melhor patch produzido"
    state["attempts"] = 3
    state["test_results"] = [
        ToolResult(
            ok=False,
            output="",
            error="Teste ainda falhou",
            exit_code=1,
        )
    ]

    result = supervisor(state)

    assert result["next_agent"] == "finish"
    assert result["next_agent"] == "finish"
    assert "limite de tentativas" in result["supervisor_reasoning"].lower()
    assert "falhas" in result["agent_instruction"].lower()
    assert len(llm.structured.calls) == 0


def test_supervisor_finishes_when_tool_budget_is_exhausted():
    """Verifica se o Supervisor encerra ao atingir o limite de ferramentas"""

    llm = FakeLLM({})
    supervisor = create_supervisor_node(llm)

    state = create_test_state()
    state["tool_calls_used"] = state["budget"].max_tool_calls

    result = supervisor(state)

    assert result["next_agent"] == "finish"
    assert len(llm.structured.calls) == 0


def test_supervisor_uses_llm_to_select_implementer():
    """Verifica se o modelo decide encaminhar para o implementador"""

    llm = FakeLLM({
        "next_agent": "implementer",
        "reasoning": "O diagnóstico possui evidências suficientes",
        "instruction": "Implemente a correção identificada",
    })

    supervisor = create_supervisor_node(llm)

    state = create_test_state()
    state["diagnosis"] = "A função não trata listas vazias"
    state["findings"] = ["Identificada ausência de validação"]

    result = supervisor(state)

    assert result["next_agent"] == "implementer"
    assert result["supervisor_reasoning"] == (
        "O diagnóstico possui evidências suficientes"
    )
    assert result["agent_instruction"] == (
        "Implemente a correção identificada"
    )

    assert len(llm.structured.calls) == 1
    assert llm.schema is SupervisorDecision


def test_supervisor_uses_llm_to_request_reinvestigation():
    """Verifica se o modelo solicita nova investigação após falha"""

    llm = FakeLLM({
        "next_agent": "investigator",
        "reasoning": "As evidências contradizem o diagnóstico anterior",
        "instruction": "Investigue novamente considerando a falha dos testes",
    })

    supervisor = create_supervisor_node(llm)

    state = create_test_state()
    state["diagnosis"] = "Causa inicialmente identificada"
    state["patch"] = "Patch que não resolveu o problema"
    state["attempts"] = 1
    state["test_results"] = [
        ToolResult(
            ok=False,
            output="",
            error="A falha continua ocorrendo",
            exit_code=1,
        )
    ]

    result = supervisor(state)

    assert result["next_agent"] == "investigator"
    assert len(llm.structured.calls) == 1


def test_supervisor_rejects_invalid_structured_response():
    """Verifica se respostas fora do schema são rejeitadas"""

    llm = FakeLLM({
        "next_agent": "tester",
        "reasoning": "Decisão inválida",
        "instruction": "Executar testes",
    })

    supervisor = create_supervisor_node(llm)

    state = create_test_state()
    state["diagnosis"] = "Causa identificada"

    with pytest.raises(RuntimeError):
        supervisor(state)

    assert len(llm.structured.calls) == 1
