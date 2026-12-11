
"""
Executor da arquitetura multiagente

Responsabilidades
- Receber o modelo de linguagem
- Receber as ferramentas do workspace
- Instanciar os tres especialistas
- Instanciar o Supervisor
- Construir o grafo multiagente
- Criar o estado inicial
- Executar o grafo LangGraph
- Devolver o estado final

O Executor coordena a infraestrutura
O raciocinio permanece nos agentes especializados
"""

from typing import cast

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


class MultiAgentExecutor:
    """
    Responsavel por preparar e executar a arquitetura multiagente
    """

    def __init__(
        self,
        llm: BaseChatModel,
        investigator_node: AgentNode | None = None,
        implementer_node: AgentNode | None = None,
        tester_node: AgentNode | None = None,
        recursion_limit: int = 50,
        *,
        tools: WorkspaceTools | None = None,
    ):
        # Valida o limite de recursao do grafo
        if recursion_limit <= 0:
            raise ValueError("O limite de recursao deve ser positivo")

        # Armazena o limite de execucao
        self.recursion_limit = recursion_limit

        # Verifica se as ferramentas foram fornecidas
        if tools is not None:

            # Cria o Investigador quando nao houver um no injetado
            if investigator_node is None:
                investigator_node = create_investigator_node(
                    llm=llm,
                    tools=tools,
                )

            # Cria o Implementador quando nao houver um no injetado
            if implementer_node is None:
                implementer_node = create_implementer_node(
                    llm=llm,
                    tools=tools,
                )

            # Cria o Testador quando nao houver um no injetado
            if tester_node is None:
                tester_node = create_tester_node(
                    tools=tools,
                )

        # Verifica se todos os especialistas foram disponibilizados
        if any(
            node is None
            for node in (
                investigator_node,
                implementer_node,
                tester_node,
            )
        ):
            raise ValueError(
                "Forneca as ferramentas do workspace ou os tres nos dos especialistas"
            )

        # Cria o no do Supervisor utilizando o modelo recebido
        supervisor_node = create_supervisor_node(llm)

        # Constrói o grafo com todos os agentes
        self.graph = build_multi_agent_graph(
            supervisor_node=supervisor_node,
            investigator_node=investigator_node,
            implementer_node=implementer_node,
            tester_node=tester_node,
        )

    def execute(
        self,
        case: IssueCase,
        budget: Budget,
    ) -> MultiAgentState:
        """
        Executa o fluxo multiagente para resolver uma issue
        """

        # Cria o estado inicial da execucao
        initial_state = create_initial_state(
            case=case,
            budget=budget,
        )

        # Executa o grafo com protecao contra ciclos excessivos
        final_state = self.graph.invoke(
            initial_state,
            config={
                "recursion_limit": self.recursion_limit,
            },
        )

        # Devolve o estado final no formato compartilhado
        return cast(MultiAgentState, final_state)
