"""
Aqui será disponibilizado o estado compartilhado entre os agentes e a função do estado inicial.
- issue
- orçamento disponivel
- informações sobre a implementação (diagnóstico, plano, patch, arquivos modificados)
- resultados dos testes
- informações de coordenação entre os agentes (qual agente deve agir a seguir, tarefas A2A abertas e concluídas)
"""


from typing import TypedDict, Literal

from src.common.schemas import IssueCase, Budget, ToolResult

class MultiAgentState(TypedDict):
    # informações recebidas
    case: IssueCase # a issue selecionada
    budget: Budget # o orçamento disponível

    # informações produzidas pelos agentes
    findings: list[str] # investigador
    diagnosis: str # investigador
    plan: str # implementador

    # implementação
    patch: str # implementador
    modified_files: list[str] # implementador

    # testes e execucao
    test_results: list[ToolResult] # testador
    attempts: int # controle da execucao
    tool_calls_used: int # controle da execucao
    last_error: str | None  # qualquer agente

    # coordenacao e A2A
    next_agent: None | Literal['investigator', 'implementer', 'tester', 'finish'] # qual agente deve agir a seguir
    agent_tasks: dict[str, str] # registrar os IDs das tarefas A2A abertas
    agent_results: dict[str, str] # registrar os resultados das tarefas A2A concluídas


def create_initial_state(case: IssueCase, budget: Budget) -> 'MultiAgentState':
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
        agent_tasks={},
        agent_results={},
    )
