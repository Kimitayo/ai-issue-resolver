
"""
Adaptadores entre os agentes remotos A2A e o LangGraph

Responsabilidades
- Converter o estado compartilhado em tarefas A2A
- Enviar instrucoes ao Investigator remoto
- Compartilhar o orçamento restante
- Recuperar e validar os resultados
- Atualizar o estado compartilhado
- Sincronizar o consumo remoto com o controlador global
"""

from collections.abc import Callable
from math import floor

from src.architectures.multi_agent.a2a.client import (
    A2AAgentClient,
)

from src.architectures.multi_agent.a2a.messages import (
    InvestigatorTaskRequest,
    InvestigatorTaskResult,
)

from src.architectures.multi_agent.budget import (
    BudgetController,
    BudgetExceededError,
)

from src.architectures.multi_agent.state import (
    MultiAgentState,
)

from src.common.schemas import Budget

# Define o contrato da fabrica de clientes
ClientFactory = Callable[[str, float], A2AAgentClient]

def _build_remaining_budget(
    controller: BudgetController,
) -> Budget:
    """Calcula o orçamento que ainda pode ser utilizado"""

    # Recupera o orçamento original e o consumo atual
    budget = controller.budget
    snapshot = controller.snapshot()

    # Calcula os recursos restantes
    remaining_attempts = (
        budget.max_attempts - snapshot.attempts
    )

    remaining_tool_calls = (
        budget.max_tool_calls - snapshot.tool_calls
    )

    remaining_tokens = (
        budget.max_tokens - (snapshot.total_tokens or 0)
    )

    remaining_seconds = floor(
        controller.remaining_seconds
    )

    # Impede iniciar uma tarefa sem recursos disponíveis
    if remaining_tool_calls <= 0:
        raise BudgetExceededError("max_tool_calls")

    if remaining_tokens <= 0:
        raise BudgetExceededError("max_tokens")

    if remaining_seconds <= 0:
        raise BudgetExceededError("max_seconds")

    # Cria um orçamento limitado ao saldo global restante
    return Budget(
        max_attempts=max(1, remaining_attempts),
        max_tool_calls=remaining_tool_calls,
        max_seconds=remaining_seconds,
        max_tokens=remaining_tokens,
    )

def create_a2a_investigator_node(
    agent_url: str,
    workspace_id: str,
    controller: BudgetController,
    timeout_seconds: float = 120,
    client_factory: ClientFactory = A2AAgentClient,
) -> Callable[[MultiAgentState], dict]:
    """
    Cria um nó LangGraph que delega a investigação via A2A
    """

    # Valida os parâmetros de comunicação
    if not agent_url.strip():
        raise ValueError("O endereço do Investigator é obrigatório")

    if not workspace_id.strip():
        raise ValueError("O workspace_id é obrigatório")

    if timeout_seconds <= 0:
        raise ValueError("O timeout deve ser positivo")

    def investigator_node(
        state: MultiAgentState,
    ) -> dict:
        """Executa uma investigação no servidor remoto"""

        # Verifica se a execução ainda possui orçamento
        controller.ensure_can_start_action()

        # Calcula o saldo disponível para o especialista remoto
        remaining_budget = _build_remaining_budget(
            controller
        )

        # Limita o timeout ao tempo restante da execução
        request_timeout = min(
            timeout_seconds,
            controller.remaining_seconds,
        )

        # Prepara o cliente de comunicação
        client = client_factory(
            agent_url,
            request_timeout,
        )

        # Monta a solicitação de investigação
        request = InvestigatorTaskRequest(
            workspace_id=workspace_id,
            case=state["case"],
            budget=remaining_budget,
            findings=list(state["findings"]),
            last_error=state["last_error"],
            agent_instruction=state["agent_instruction"],
        )

        # Envia a tarefa e recupera o Artifact validado
        result = client.send_task(
            request=request,
            response_model=InvestigatorTaskResult,
            artifact_name="investigation_result",
        )

        # Sincroniza o consumo remoto com o controlador global
        controller.record_remote_usage(
            tool_calls=result.tool_calls_used,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            exhausted_reason=result.exhausted_reason,
        )

        # Recupera os resultados produzidos pelo especialista
        findings = list(result.findings)

        # Só permite utilizar diagnósticos de investigações concluídas
        diagnosis = (
            result.diagnosis
            if result.status == "completed"
            else ""
        )

        # Recupera eventuais falhas da execução remota
        last_error = result.last_error

        if result.status == "failed" and not last_error:
            last_error = (
                "O Investigator remoto informou uma falha sem detalhes"
            )

        if result.status == "budget_exceeded" and not last_error:
            last_error = (
                "O orçamento do Investigator remoto foi esgotado"
            )

        # Preserva os resultados A2A no estado compartilhado
        agent_results = dict(state["agent_results"])

        agent_results["investigator"] = (
            result.model_dump_json()
        )

        # Devolve as atualizações ao LangGraph
        return {
            "findings": findings,
            "diagnosis": diagnosis,
            "last_error": last_error,
            "tool_calls_used": controller.snapshot().tool_calls,
            "agent_results": agent_results,
        }

    return investigator_node