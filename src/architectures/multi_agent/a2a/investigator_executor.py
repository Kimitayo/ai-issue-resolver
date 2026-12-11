
"""
Executor A2A do agente Investigator

Responsabilidades
- Receber tarefas pelo protocolo A2A
- Validar os dados recebidos
- Recuperar as ferramentas do workspace
- Preparar o estado compartilhado
- Executar o Investigator existente
- Controlar o consumo local da tarefa
- Devolver resultados como artifacts A2A
"""

import asyncio
import logging

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from a2a.helpers import (
    get_data_parts,
    new_data_part,
    new_task_from_user_message,
    new_text_message,
)

from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater

from langchain_core.language_models.chat_models import BaseChatModel

from src.common.contracts import WorkspaceTools

from src.architectures.multi_agent.state import (
    MultiAgentState,
    create_initial_state,
)

from src.architectures.multi_agent.budget import (
    BudgetController,
)

from src.architectures.multi_agent.budget_adapters import (
    BudgetedLLM,
    BudgetedWorkspaceTools,
)

from src.architectures.multi_agent.agents.investigator import (
    create_investigator_node,
)

from src.architectures.multi_agent.a2a.messages import (
    InvestigatorTaskRequest,
    InvestigatorTaskResult,
)


logger = logging.getLogger(__name__)


# Define o contrato de execucao do especialista
InvestigatorNode = Callable[
    [MultiAgentState],
    dict[str, Any],
]


# Define o contrato do ambiente que fornece ferramentas
ToolsProvider = Callable[
    [str],
    WorkspaceTools,
]


@dataclass(frozen=True)
class InvestigatorRuntime:
    """Agrupa as dependencias de uma execucao"""

    node: InvestigatorNode
    controller: BudgetController


# Define a fabrica de execucoes do Investigator
RuntimeFactory = Callable[
    [InvestigatorTaskRequest],
    InvestigatorRuntime,
]


def create_investigator_runtime_factory(
    llm: BaseChatModel,
    tools_provider: ToolsProvider,
) -> RuntimeFactory:
    """
    Cria uma fabrica de execucoes isoladas do Investigator
    """

    def build_runtime(
        request: InvestigatorTaskRequest,
    ) -> InvestigatorRuntime:

        # Cria um controlador para o saldo recebido na tarefa
        controller = BudgetController(request.budget)

        # Recupera as ferramentas do workspace solicitado
        tools = tools_provider(request.workspace_id)

        # Aplica os adaptadores de controle de orçamento
        budgeted_tools = BudgetedWorkspaceTools(
            tools,
            controller,
        )

        budgeted_llm = cast(
            BaseChatModel,
            BudgetedLLM(
                llm,
                controller,
            ),
        )

        # Cria o especialista utilizando as dependencias controladas
        node = create_investigator_node(
            llm=budgeted_llm,
            tools=budgeted_tools,
        )

        return InvestigatorRuntime(
            node=node,
            controller=controller,
        )

    return build_runtime


class InvestigatorA2AExecutor(AgentExecutor):
    """Executa tarefas A2A utilizando o agente Investigator existente"""

    def __init__(
        self,
        runtime_factory: RuntimeFactory,
    ):
        self.runtime_factory = runtime_factory

    @staticmethod
    def _parse_request(message) -> InvestigatorTaskRequest:
        """Valida a mensagem estruturada recebida"""

        # Recupera os dados enviados nos Data Parts
        data_parts = get_data_parts(message.parts)

        # Exige exatamente um objeto estruturado
        if len(data_parts) != 1:
            raise ValueError(
                "A tarefa deve conter exatamente um objeto JSON"
            )

        if not isinstance(data_parts[0], dict):
            raise ValueError(
                "O conteudo da tarefa deve ser um objeto JSON"
            )

        # Valida os dados conforme o contrato de entrada
        return InvestigatorTaskRequest.model_validate(
            data_parts[0]
        )

    @staticmethod
    def _prepare_state(
        request: InvestigatorTaskRequest,
    ) -> MultiAgentState:
        """Prepara o estado recebido pelo especialista"""

        # Cria o estado utilizando a funcao oficial do projeto
        state = create_initial_state(
            case=request.case,
            budget=request.budget,
        )

        # Recupera as evidencias anteriores
        state["findings"] = list(request.findings)

        # Recupera o erro anterior
        state["last_error"] = request.last_error

        # Registra a instrucao do Supervisor
        state["agent_instruction"] = request.agent_instruction

        return state

    async def execute(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        """Recebe e executa uma tarefa A2A"""

        # Recupera a mensagem recebida
        message = context.message

        if message is None:
            raise ValueError("A mensagem A2A nao foi fornecida")

        # Recupera ou cria a tarefa A2A
        task = context.current_task

        if task is None:
            task = new_task_from_user_message(message)
            await event_queue.enqueue_event(task)

        # Cria o atualizador do ciclo de vida da tarefa
        updater = TaskUpdater(
            event_queue=event_queue,
            task_id=task.id,
            context_id=task.context_id,
        )

        try:

            # Informa que a tarefa comecou
            await updater.start_work()

            # Valida a mensagem recebida
            request = self._parse_request(message)

            # Prepara o runtime do especialista
            runtime = self.runtime_factory(request)

            # Monta o estado de entrada
            state = self._prepare_state(request)

            # Executa o Investigator sem bloquear o event loop
            updates = await asyncio.to_thread(
                runtime.node,
                state,
            )

            if not isinstance(updates, dict):
                raise TypeError(
                    "O Investigator deve retornar um dicionario"
                )

            # Recupera o consumo desta tarefa
            snapshot = runtime.controller.snapshot()

            # Recupera os resultados produzidos pelo especialista
            findings = updates.get(
                "findings",
                state["findings"],
            )

            diagnosis = updates.get("diagnosis", "")
            last_error = updates.get("last_error")

            # Determina a situacao da investigacao
            if snapshot.exhausted_reason:
                status = "budget_exceeded"

            elif last_error:
                status = "failed"

            elif diagnosis.strip():
                status = "completed"

            else:
                status = "incomplete"

            # Monta o resultado estruturado
            result = InvestigatorTaskResult(
                case_id=request.case.case_id,
                workspace_id=request.workspace_id,
                findings=findings,
                diagnosis=diagnosis,
                status=status,
                tool_calls_used=snapshot.tool_calls,
                input_tokens=snapshot.input_tokens,
                output_tokens=snapshot.output_tokens,
                elapsed_seconds=snapshot.elapsed_seconds,
                exhausted_reason=snapshot.exhausted_reason,
                last_error=last_error,
            )

            # Devolve o resultado como um Artifact estruturado
            await updater.add_artifact(
                parts=[
                    new_data_part(
                        result.model_dump(mode="json"),
                        media_type="application/json",
                    )
                ],
                name="investigation_result",
            )

            # Finaliza a tarefa
            await updater.complete(
                message=new_text_message(
                    "Investigacao concluida"
                )
            )

        except Exception as exc:

            # Registra a falha no servidor
            logger.exception(
                "Falha durante a execucao A2A do Investigator"
            )

            # Informa que a tarefa falhou
            await updater.failed(
                message=new_text_message(
                    f"Falha na investigacao: {type(exc).__name__}"
                )
            )

    async def cancel(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        """Trata solicitacoes de cancelamento"""

        # Recupera a tarefa atual
        task = context.current_task

        if task is None:
            return

        # Atualiza o estado da tarefa para cancelada
        updater = TaskUpdater(
            event_queue=event_queue,
            task_id=task.id,
            context_id=task.context_id,
        )

        await updater.cancel(
            message=new_text_message(
                "Cancelamento solicitado"
            )
        )
