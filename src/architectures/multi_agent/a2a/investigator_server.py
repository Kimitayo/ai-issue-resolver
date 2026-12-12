
"""
Servidor HTTP A2A do Investigator

Responsabilidades
- Recuperar o Agent Card do Investigator
- Criar o executor A2A
- Configurar o armazenamento de tarefas
- Expor o endpoint de descoberta
- Expor o endpoint JSON-RPC
- Disponibilizar a aplicacao ASGI
"""

from a2a.server.request_handlers import DefaultRequestHandler

from a2a.server.routes import (
    create_agent_card_routes,
    create_jsonrpc_routes,
)

from a2a.server.tasks import InMemoryTaskStore

from starlette.applications import Starlette

from src.architectures.multi_agent.a2a.cards import (
    create_agent_cards,
)

from src.architectures.multi_agent.a2a.investigator_executor import (
    InvestigatorA2AExecutor,
    RuntimeFactory,
    create_investigator_runtime_factory,
)

from src.common.contracts import WorkspaceTools
from langchain_core.language_models.chat_models import BaseChatModel


def create_investigator_server(
    runtime_factory: RuntimeFactory,
) -> Starlette:
    """Monta a aplicacao HTTP do Investigator"""

    # Recupera o Agent Card do especialista
    investigator_card = create_agent_cards()["investigator"]

    # Cria o executor responsavel pelas tarefas recebidas
    agent_executor = InvestigatorA2AExecutor(
        runtime_factory=runtime_factory,
    )

    # Configura o tratamento das requisicoes A2A
    request_handler = DefaultRequestHandler(
        agent_executor=agent_executor,
        task_store=InMemoryTaskStore(),
        agent_card=investigator_card,
    )

    # Disponibiliza as rotas de descoberta e comunicacao
    routes = [
        *create_agent_card_routes(investigator_card),
        *create_jsonrpc_routes(request_handler, "/"),
    ]

    # Cria a aplicacao ASGI
    return Starlette(routes=routes)


def run_investigator_server(
    llm: BaseChatModel,
    tools_provider,
    host: str = "127.0.0.1",
    port: int = 8101,
) -> None:
    """Inicia o servidor A2A do Investigator"""

    import uvicorn

    # Cria a fabrica de execucoes do especialista
    runtime_factory = create_investigator_runtime_factory(
        llm=llm,
        tools_provider=tools_provider,
    )

    # Monta a aplicacao HTTP
    app = create_investigator_server(
        runtime_factory=runtime_factory,
    )

    # Inicia o servidor
    uvicorn.run(
        app,
        host=host,
        port=port,
    )
