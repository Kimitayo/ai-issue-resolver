
"""
Estado compartilhado entre os agentes da arquitetura multiagente

Responsabilidades
- Armazenar a issue e o orçamento
- Compartilhar informações produzidas pelos especialistas
- Registrar resultados dos testes
- Controlar tentativas e chamadas de ferramentas
- Registrar decisões e instruções do Supervisor
- Armazenar informações de coordenação A2A
"""

from typing import TypedDict, Literal

from src.common.schemas import IssueCase, Budget, ToolResult


class MultiAgentState(TypedDict):
    # Informações recebidas
    case: IssueCase
    budget: Budget

    # Informações produzidas pelo investigador
    findings: list[str]
    diagnosis: str

    # Informações produzidas pelo implementador
    plan: str
    patch: str
    modified_files: list[str]

    # Informações produzidas pelo testador
    test_results: list[ToolResult]

    # Controle da execução
    attempts: int
    tool_calls_used: int
    last_error: str | None

    # Decisões e instruções do Supervisor
    next_agent: None | Literal[
        'investigator',
        'implementer',
        'tester',
        'finish'
    ]
    supervisor_reasoning: str
    agent_instruction: str

    # Coordenação A2A
    agent_tasks: dict[str, str]
    agent_results: dict[str, str]


def create_initial_state(
    case: IssueCase,
    budget: Budget
) -> MultiAgentState:
    """
    Cria o estado inicial de uma execução multiagente
    """

    return MultiAgentState(
        case=case,
        budget=budget,
        findings=[],
        diagnosis='',
        plan='',
        patch='',
        modified_files=[],
        test_results=[],
        attempts=0,
        tool_calls_used=0,
        last_error=None,
        next_agent=None,
        supervisor_reasoning='',
        agent_instruction='',
        agent_tasks={},
        agent_results={},
    )
