
"""
Testes automatizados do grafo da arquitetura multiagente

Verifica
- Registro e execução dos nós
- Roteamento dinâmico do Supervisor
- Retorno dos especialistas ao Supervisor
- Encerramento do grafo
- Tratamento de destinos inválidos
"""

import pytest

from langgraph.graph import END

from src.common.schemas import IssueCase, Budget, ToolResult
from src.architectures.multi_agent.state import create_initial_state
from src.architectures.multi_agent.graph import (
    ROUTE_MAP,
    build_multi_agent_graph,
    route_supervisor,
)


def create_test_state():
    """Cria um estado válido para os testes"""

    case = IssueCase(
        case_id="test-001",
        repository="owner/repository",
        issue_number=1,
        title="Test issue",
        description="Issue criada para testes automatizados",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Teste automatizado",
    )

    return create_initial_state(case, Budget())


@pytest.mark.parametrize(
    "destination",
    ["investigator", "implementer", "tester"],
)
def test_supervisor_routes_to_selected_specialist(destination):
    """Verifica se o Supervisor encaminha a execução ao especialista correto"""

    execution_order = []
    supervisor_calls = 0

    def supervisor_node(state):
        nonlocal supervisor_calls

        execution_order.append("supervisor")
        supervisor_calls += 1

        if supervisor_calls == 1:
            return {"next_agent": destination}

        return {"next_agent": "finish"}

    def investigator_node(state):
        execution_order.append("investigator")

        return {
            "findings": ["Erro identificado"],
            "diagnosis": "Causa identificada",
        }

    def implementer_node(state):
        execution_order.append("implementer")

        return {
            "plan": "Corrigir a função",
            "patch": "Patch de teste",
            "modified_files": ["example.py"],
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

    graph = build_multi_agent_graph(
        supervisor_node=supervisor_node,
        investigator_node=investigator_node,
        implementer_node=implementer_node,
        tester_node=tester_node,
    )

    result = graph.invoke(create_test_state())

    assert execution_order == [
        "supervisor",
        destination,
        "supervisor",
    ]

    assert supervisor_calls == 2
    assert result["next_agent"] == "finish"

    if destination == "investigator":
        assert result["findings"] == ["Erro identificado"]
        assert result["diagnosis"] == "Causa identificada"

    elif destination == "implementer":
        assert result["plan"] == "Corrigir a função"
        assert result["patch"] == "Patch de teste"
        assert result["modified_files"] == ["example.py"]

    elif destination == "tester":
        assert result["test_results"][0].ok is True


def test_supervisor_can_finish_immediately():
    """Verifica se o Supervisor consegue encerrar sem chamar especialistas"""

    execution_order = []

    def supervisor_node(state):
        execution_order.append("supervisor")

        return {"next_agent": "finish"}

    def unexpected_node(state):
        pytest.fail("Um especialista não deveria ser executado")

    graph = build_multi_agent_graph(
        supervisor_node=supervisor_node,
        investigator_node=unexpected_node,
        implementer_node=unexpected_node,
        tester_node=unexpected_node,
    )

    result = graph.invoke(create_test_state())

    assert execution_order == ["supervisor"]
    assert result["next_agent"] == "finish"


def test_route_supervisor_rejects_none():
    """Verifica se uma decisão ausente é rejeitada"""

    state = create_test_state()

    assert state["next_agent"] is None

    with pytest.raises(ValueError):
        route_supervisor(state)


def test_route_supervisor_rejects_invalid_destination():
    """Verifica se destinos inexistentes são rejeitados"""

    state = create_test_state()

    state["next_agent"] = "invalid_agent"

    with pytest.raises(ValueError):
        route_supervisor(state)


def test_finish_route_maps_to_langgraph_end():
    """Verifica se o destino finish está associado ao END do LangGraph"""

    assert ROUTE_MAP["finish"] == END
