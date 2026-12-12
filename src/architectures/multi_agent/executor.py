
"""
Executor da arquitetura multiagente

Responsabilidades
- Receber o modelo de linguagem
- Receber as ferramentas do workspace
- Criar um controlador global por execução
- Instanciar os três especialistas
- Permitir Investigator local ou remoto via A2A
- Instanciar o Supervisor
- Compartilhar os adaptadores de orçamento
- Construir o grafo multiagente
- Executar o grafo LangGraph
- Disponibilizar as métricas finais do orçamento

O Executor coordena a infraestrutura.
O raciocínio permanece nos agentes especializados.
"""

from typing import Any, cast

from langchain_core.language_models.chat_models import BaseChatModel

from src.common.contracts import WorkspaceTools
from src.common.schemas import IssueCase, Budget

from src.architectures.multi_agent.state import (
    MultiAgentState,
    create_initial_state,
)

from src.architectures.multi_agent.graph import (
    AgentNode,
    build_multi_agent_graph,
)

from src.architectures.multi_agent.budget import (
    BudgetController,
    BudgetSnapshot,
    BudgetExceededError,
)

from src.architectures.multi_agent.budget_adapters import (
    BudgetedLLM,
    BudgetedWorkspaceTools,
)

from src.architectures.multi_agent.supervisor import (
    create_supervisor_node,
)

from src.architectures.multi_agent.agents.investigator import (
    create_investigator_node,
)

from src.architectures.multi_agent.agents.implementer import (
    create_implementer_node,
)

from src.architectures.multi_agent.agents.tester import (
    create_tester_node,
)

# Adaptador do Investigator remoto via A2A
from src.architectures.multi_agent.a2a.nodes import (
    create_a2a_investigator_node,
)


def _find_budget_error(
    error: BaseException,
) -> BudgetExceededError | None:
    """Procura uma exceção de orçamento na cadeia de erros."""

    current = error

    while current is not None:

        if isinstance(current, BudgetExceededError):
            return current

        current = current.__cause__ or current.__context__

    return None


class MultiAgentExecutor:
    """Responsável por preparar e executar a arquitetura multiagente."""

    def __init__(
        self,
        llm: BaseChatModel,
        investigator_node: AgentNode | None = None,
        implementer_node: AgentNode | None = None,
        tester_node: AgentNode | None = None,
        recursion_limit: int = 50,
        *,
        tools: WorkspaceTools | None = None,
        investigator_url: str | None = None,
        workspace_id: str | None = None,
        investigator_timeout_seconds: float = 120,
    ):

        if recursion_limit <= 0:
            raise ValueError(
                "O limite de recursão deve ser positivo"
            )

        # URL e workspace devem ser informados juntos
        if (investigator_url is None) != (workspace_id is None):
            raise ValueError(
                "investigator_url e workspace_id devem ser fornecidos juntos"
            )

        # Valida a configuração do Investigator remoto
        if investigator_url is not None:

            if not investigator_url.strip():
                raise ValueError(
                    "O endereço do Investigator é obrigatório"
                )

            if not workspace_id or not workspace_id.strip():
                raise ValueError(
                    "O workspace_id é obrigatório"
                )

            if investigator_node is not None:
                raise ValueError(
                    "Não informe investigator_node quando "
                    "utilizar o Investigator remoto"
                )

            investigator_url = investigator_url.strip().rstrip("/")
            workspace_id = workspace_id.strip()

        if investigator_timeout_seconds <= 0:
            raise ValueError(
                "O timeout do Investigator deve ser positivo"
            )

        self.llm = llm
        self.tools = tools
        self.recursion_limit = recursion_limit

        # Configurações de comunicação remota
        self.investigator_url = investigator_url
        self.workspace_id = workspace_id
        self.investigator_timeout_seconds = (
            investigator_timeout_seconds
        )

        # Preserva os nós injetados para testes ou customizações
        self._investigator_node = investigator_node
        self._implementer_node = implementer_node
        self._tester_node = tester_node

        # Verifica se existem dependências suficientes
        remote_investigator = investigator_url is not None

        missing_investigator = (
            investigator_node is None
            and not remote_investigator
        )

        if tools is None and (
            missing_investigator
            or implementer_node is None
            or tester_node is None
        ):
            raise ValueError(
                "Forneça as ferramentas ou os nós locais "
                "necessários para os especialistas"
            )

        self.graph = None
        self.budget_controller: BudgetController | None = None
        self.budget_snapshot: BudgetSnapshot | None = None

    def _instrument_node(
        self,
        node: AgentNode,
        controller: BudgetController,
        *,
        track_attempts: bool = False,
        sync_tool_calls: bool = False,
    ) -> AgentNode:
        """Adiciona contabilização ao resultado de um especialista."""

        def instrumented_node(
            state: MultiAgentState,
        ) -> dict[str, Any]:

            updates = node(state)

            if not isinstance(updates, dict):
                raise TypeError(
                    "O especialista deve retornar um dicionário"
                )

            updates = dict(updates)

            # Registra as tentativas produzidas pelo Implementador
            if track_attempts:

                previous = state["attempts"]
                current = updates.get("attempts", previous)

                if current < previous:
                    raise ValueError(
                        "O número de tentativas não pode diminuir"
                    )

                for _ in range(current - previous):
                    controller.record_attempt()

            # Sincroniza o contador global de ferramentas
            if sync_tool_calls:
                updates["tool_calls_used"] = (
                    controller.snapshot().tool_calls
                )

            return updates

        return instrumented_node

    def execute(
        self,
        case: IssueCase,
        budget: Budget,
    ) -> MultiAgentState:
        """Executa o fluxo multiagente para resolver uma issue."""

        # Cria um controlador exclusivo para esta execução
        controller = BudgetController(budget)

        self.budget_controller = controller
        self.budget_snapshot = None

        # Cria os adaptadores compartilhados
        budgeted_llm = BudgetedLLM(
            self.llm,
            controller,
        )

        llm_for_nodes = cast(BaseChatModel, budgeted_llm)

        budgeted_tools = (
            BudgetedWorkspaceTools(self.tools, controller)
            if self.tools is not None
            else None
        )

        # Recupera os nós injetados ou prepara os especialistas
        investigator_node = self._investigator_node
        implementer_node = self._implementer_node
        tester_node = self._tester_node

        investigator_uses_budgeted_tools = False
        implementer_uses_budgeted_tools = False
        tester_uses_budgeted_tools = False

        # Cria o Investigador
        if investigator_node is None:

            if self.investigator_url is not None:

                # Cria o adaptador para o Investigator remoto
                investigator_node = create_a2a_investigator_node(
                    agent_url=self.investigator_url,
                    workspace_id=self.workspace_id,
                    controller=controller,
                    timeout_seconds=(
                        self.investigator_timeout_seconds
                    ),
                )

            else:

                if budgeted_tools is None:
                    raise ValueError(
                        "Ferramentas necessárias para criar "
                        "o Investigator local"
                    )

                # Mantém a execução local como padrão
                investigator_node = create_investigator_node(
                    llm=llm_for_nodes,
                    tools=budgeted_tools,
                )

                investigator_uses_budgeted_tools = True

        # Cria o Implementador
        if implementer_node is None:

            if budgeted_tools is None:
                raise ValueError(
                    "Ferramentas necessárias para criar o Implementador"
                )

            implementer_node = create_implementer_node(
                llm=llm_for_nodes,
                tools=budgeted_tools,
            )

            implementer_uses_budgeted_tools = True

        # Cria o Testador
        if tester_node is None:

            if budgeted_tools is None:
                raise ValueError(
                    "Ferramentas necessárias para criar o Testador"
                )

            tester_node = create_tester_node(
                tools=budgeted_tools,
            )

            tester_uses_budgeted_tools = True

        # Instrumenta os especialistas
        investigator_node = self._instrument_node(
            investigator_node,
            controller,
            sync_tool_calls=investigator_uses_budgeted_tools,
        )

        implementer_node = self._instrument_node(
            implementer_node,
            controller,
            track_attempts=True,
            sync_tool_calls=implementer_uses_budgeted_tools,
        )

        tester_node = self._instrument_node(
            tester_node,
            controller,
            sync_tool_calls=tester_uses_budgeted_tools,
        )

        # Cria o Supervisor utilizando o mesmo modelo adaptado
        supervisor_node = create_supervisor_node(llm_for_nodes)

        def safe_supervisor_node(
            state: MultiAgentState,
        ) -> dict[str, Any]:
            """Trata o esgotamento de orçamento durante a decisão."""

            try:
                return supervisor_node(state)

            except Exception as exc:

                budget_error = _find_budget_error(exc)

                if budget_error is None:
                    raise

                return {
                    "next_agent": "finish",
                    "supervisor_reasoning": (
                        f"Orçamento esgotado: {budget_error.reason}"
                    ),
                    "agent_instruction": (
                        "Encerrar a execução e documentar "
                        "as evidências disponíveis"
                    ),
                }

        # Constrói um grafo exclusivo para esta execução
        self.graph = build_multi_agent_graph(
            supervisor_node=safe_supervisor_node,
            investigator_node=investigator_node,
            implementer_node=implementer_node,
            tester_node=tester_node,
        )

        # Cria o estado inicial
        initial_state = create_initial_state(
            case=case,
            budget=budget,
        )

        try:

            # Executa o grafo com proteção contra ciclos excessivos
            final_state = self.graph.invoke(
                initial_state,
                config={
                    "recursion_limit": self.recursion_limit,
                },
            )

        finally:

            # Preserva as métricas mesmo quando a execução falhar
            self.budget_snapshot = controller.snapshot()

        # Converte o estado retornado em dicionário
        final_state = dict(final_state)

        # Sincroniza as tentativas contabilizadas
        final_state["attempts"] = self.budget_snapshot.attempts

        # Sincroniza as chamadas quando os adaptadores foram utilizados
        if any((
            investigator_uses_budgeted_tools,
            implementer_uses_budgeted_tools,
            tester_uses_budgeted_tools,
        )):
            final_state["tool_calls_used"] = (
                self.budget_snapshot.tool_calls
            )

        return cast(MultiAgentState, final_state)
