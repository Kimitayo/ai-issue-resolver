
"""
Teste de integracao HTTP real entre o cliente e o servidor A2A.

Verifica:
- Inicializacao do servidor HTTP com Uvicorn
- Descoberta do Agent Card
- Comunicacao pelo protocolo JSON-RPC
- Envio de uma tarefa estruturada
- Execucao do Investigator no servidor
- Retorno do Artifact estruturado
- Validacao da resposta pelo cliente

Utiliza um especialista simulado para nao depender de chamadas
externas ao modelo de linguagem durante o teste.
"""

import socket
import threading
import time

from pathlib import Path

import uvicorn

from src.common.schemas import Budget, IssueCase

from src.architectures.multi_agent.budget import BudgetController

from src.architectures.multi_agent.a2a.client import (
    A2AAgentClient,
)

from src.architectures.multi_agent.a2a.messages import (
    InvestigatorTaskRequest,
    InvestigatorTaskResult,
)

from src.architectures.multi_agent.a2a.investigator_executor import (
    InvestigatorRuntime,
)

from src.architectures.multi_agent.a2a.investigator_server import (
    create_investigator_server,
)

def test_real_http_communication_with_investigator(monkeypatch):
    """Testa a comunicacao completa entre cliente e servidor HTTP"""

    # Carrega uma issue valida da fixture do projeto
    fixture_path = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "issue.json"
    )

    case = IssueCase.model_validate_json(
        fixture_path.read_text(encoding="utf-8")
    )

    budget = Budget()

    # Cria um especialista simulado para executar no servidor
    def runtime_factory(request):

        def fake_investigator(state):

            assert state["case"].case_id == request.case.case_id

            return {
                "findings": [
                    "Arquivo responsavel pela validacao identificado",
                    "Condicao incorreta encontrada",
                ],
                "diagnosis": (
                    "A funcao utiliza uma condicao incorreta "
                    "durante a validacao."
                ),
                "last_error": None,
            }

        return InvestigatorRuntime(
            node=fake_investigator,
            controller=BudgetController(request.budget),
        )

    # Reserva uma porta local disponivel
    server_socket = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM,
    )

    server_socket.setsockopt(
        socket.SOL_SOCKET,
        socket.SO_REUSEADDR,
        1,
    )

    server_socket.bind(("127.0.0.1", 0))
    server_socket.listen(128)

    port = server_socket.getsockname()[1]

    agent_url = f"http://127.0.0.1:{port}"

    # Configura o Agent Card com a mesma porta do servidor
    monkeypatch.setenv(
        "A2A_INVESTIGATOR_URL",
        agent_url,
    )

    # Monta a aplicacao real do servidor A2A
    app = create_investigator_server(
        runtime_factory=runtime_factory,
    )

    # Configura o servidor HTTP
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        lifespan="off",
    )

    server = uvicorn.Server(config)

    # Inicializa o servidor em uma thread separada
    thread = threading.Thread(
        target=server.run,
        kwargs={"sockets": [server_socket]},
        daemon=True,
    )

    thread.start()

    try:

        # Aguarda o servidor ficar disponivel
        deadline = time.monotonic() + 10

        while (
            not server.started
            and thread.is_alive()
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)

        assert server.started, (
            "O servidor A2A nao iniciou corretamente"
        )

        # Monta a tarefa que sera enviada ao Investigator
        request = InvestigatorTaskRequest(
            workspace_id="workspace-http-test",
            case=case,
            budget=budget,
            agent_instruction="Investigue a causa do problema",
        )

        # Cria o cliente A2A apontando para o servidor real
        client = A2AAgentClient(
            agent_url=agent_url,
            timeout_seconds=20,
        )

        # Envia a tarefa pela rede e aguarda o resultado
        result = client.send_task(
            request=request,
            response_model=InvestigatorTaskResult,
            artifact_name="investigation_result",
        )

        # Valida o resultado recebido
        assert result.case_id == case.case_id

        assert result.workspace_id == "workspace-http-test"

        assert result.status == "completed"

        assert len(result.findings) == 2

        assert "condicao incorreta" in result.diagnosis.lower()

        assert result.tool_calls_used == 0

        assert result.last_error is None

    finally:

        # Solicita o encerramento do servidor
        server.should_exit = True

        # Aguarda a finalizacao da thread
        thread.join(timeout=10)

        server_socket.close()

        assert not thread.is_alive(), (
            "O servidor A2A nao encerrou corretamente"
        )