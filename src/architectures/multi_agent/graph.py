
"""
Grafo de orquestracao da arquitetura multiagente

Responsabilidades
- Registrar os nos dos especialistas
- Registrar o no do Supervisor
- Definir o ponto inicial da execucao
- Encaminhar as decisoes do Supervisor
- Retornar o controle dos especialistas ao Supervisor
- Encerrar o grafo quando solicitado
"""

from collections.abc import Callable
from typing import Any

from langgraph.graph import StateGraph, START, END

from src.architectures.multi_agent.state import MultiAgentState


# Define o contrato de um no do grafo
AgentNode = Callable[[MultiAgentState], dict[str, Any]]


# Mapeia as decisoes do Supervisor para os destinos do grafo
ROUTE_MAP = {
    "investigator": "investigator",
    "implementer": "implementer",
    "tester": "tester",
    "finish": END,
}


def route_supervisor(state: MultiAgentState) -> str:
    """
    Identifica o destino definido pelo Supervisor
    """

    # Recupera a decisao registrada no estado
    destination = state.get("next_agent")

    # Impede o roteamento sem uma decisao valida
    if destination is None:
        raise ValueError("O Supervisor nao definiu o proximo agente")

    # Impede o encaminhamento para destinos desconhecidos
    if destination not in ROUTE_MAP:
        raise ValueError(
            f"Destino invalido definido pelo Supervisor: {destination}"
        )

    # Retorna o destino correspondente no grafo
    return ROUTE_MAP[destination]


def build_multi_agent_graph(
    supervisor_node: AgentNode,
    investigator_node: AgentNode,
    implementer_node: AgentNode,
    tester_node: AgentNode,
):
    """
    Constroi e compila o grafo da arquitetura multiagente
    """

    # Cria o grafo utilizando o estado compartilhado
    builder = StateGraph(MultiAgentState)

    # Registra o Supervisor
    builder.add_node("supervisor", supervisor_node)

    # Registra os especialistas
    builder.add_node("investigator", investigator_node)
    builder.add_node("implementer", implementer_node)
    builder.add_node("tester", tester_node)

    # Define o Supervisor como ponto inicial
    builder.add_edge(START, "supervisor")

    # Define o roteamento dinamico apos a decisao do Supervisor
    builder.add_conditional_edges(
        "supervisor",
        route_supervisor,
    )

    # Devolve o controle ao Supervisor apos cada especialista
    builder.add_edge("investigator", "supervisor")
    builder.add_edge("implementer", "supervisor")
    builder.add_edge("tester", "supervisor")

    # Compila o grafo para permitir sua execucao
    return builder.compile()
