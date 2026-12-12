
"""
Teste de integracao entre Executor e Investigator via HTTP

Responsabilidades
- Iniciar o servidor A2A em outro processo Python
- Aguardar a disponibilidade do Agent Card
- Executar o Executor com Investigator remoto
- Validar a comunicacao HTTP real
- Verificar o retorno do Artifact
- Validar a continuidade do grafo LangGraph
- Conferir a sincronizacao do orcamento global

O servidor utiliza um especialista simulado
O cliente A2A e o Executor utilizam implementacoes reais
"""

import os
import socket
import subprocess
import sys
import textwrap
import time

from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError

import pytest

from src.common.schemas import (
    Budget,
    IssueCase,
    ToolResult,
)

from src.architectures.multi_agent.executor import (
    MultiAgentExecutor,
)

from src.architectures.multi_agent.supervisor import (
    SupervisorDecision,
)


class FakeStructuredLLM:
    """Simula a resposta estruturada do Supervisor"""

    def invoke(self, messages):

        return {
            "next_agent": "implementer",
            "reasoning": "O diagnostico remoto apresenta evidencias suficientes",
            "instruction": "Implemente a correcao identificada",
        }


class FakeLLM:
    """Fornece a saida estruturada utilizada pelo Supervisor"""

    def with_structured_output(self, schema):

        assert schema is SupervisorDecision

        return FakeStructuredLLM()


def create_test_case():
    """Cria uma issue ficticia para o teste"""

    return IssueCase(
        case_id="a2a-process-test-001",
        repository="owner/repository",
        issue_number=1,
        title="Corrigir validacao",
        description="A validacao apresenta comportamento incorreto",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Teste de integracao A2A",
    )


def create_server_process(port: int, project_root: Path):
    """Inicia o servidor A2A em outro processo Python"""

    # Codigo executado pelo processo independente
    server_code = textwrap.dedent(
        f"""
        import os
        import uvicorn

        from src.architectures.multi_agent.a2a.investigator_server import (
            create_investigator_server,
        )

        from src.architectures.multi_agent.a2a.investigator_executor import (
            InvestigatorRuntime,
        )

        from src.architectures.multi_agent.budget import (
            BudgetController,
        )

        # Define o endereco utilizado pelo Agent Card
        host = "127.0.0.1"
        port = {port}

        os.environ["A2A_INVESTIGATOR_URL"] = (
            "http://127.0.0.1:" + str(port)
        )

        # Cria o runtime recebido pelo servidor
        def runtime_factory(request):

            controller = BudgetController(request.budget)

            def investigator_node(state):

                # Simula uma chamada de ferramenta remota
                controller.record_tool_call()

                return {{
                    "findings": [
                        "Arquivo src/validator.py identificado",
                        "Condicao incorreta encontrada",
                    ],
                    "diagnosis": (
                        "A causa do problema esta na validacao "
                        "de entradas vazias"
                    ),
                    "last_error": None,
                }}

            return InvestigatorRuntime(
                node=investigator_node,
                controller=controller,
            )

        # Monta a aplicacao HTTP A2A
        app = create_investigator_server(
            runtime_factory=runtime_factory,
        )

        # Inicia o servidor no processo independente
        uvicorn.run(
            app,
            host=host,
            port=port,
            log_level="error",
        )
        """
    )

    # Prepara o ambiente do processo filho
    environment = os.environ.copy()

    environment["A2A_INVESTIGATOR_URL"] = (
        f"http://127.0.0.1:{port}"
    )

    environment["PYTHONPATH"] = (
        str(project_root)
        + os.pathsep
        + environment.get("PYTHONPATH", "")
    )

    # Inicia o servidor usando o mesmo ambiente virtual
    return subprocess.Popen(
        [
            sys.executable,
            "-c",
            server_code,
        ],
        cwd=project_root,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )


def wait_for_server(
    process: subprocess.Popen,
    agent_url: str,
    timeout_seconds: float = 15,
):
    """Aguarda o servidor HTTP ficar disponivel"""

    # Define o prazo maximo de inicializacao
    deadline = time.monotonic() + timeout_seconds

    agent_card_url = (
        agent_url + "/.well-known/agent-card.json"
    )

    while time.monotonic() < deadline:

        # Verifica se o processo encerrou inesperadamente
        if process.poll() is not None:
            raise RuntimeError(
                "O processo do servidor A2A encerrou antes de iniciar"
            )

        try:

            # Verifica se o Agent Card responde pela rede
            with urlopen(
                agent_card_url,
                timeout=1,
            ) as response:

                if response.status == 200:
                    return

        except (URLError, TimeoutError, OSError):

            # Aguarda antes de tentar novamente
            time.sleep(0.1)

    raise TimeoutError(
        "O servidor A2A nao ficou disponivel dentro do prazo"
    )


def test_executor_uses_real_http_investigator_process():

    # Identifica a raiz do projeto
    project_root = Path(__file__).resolve().parents[1]

    # Reserva uma porta local disponivel
    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM,
    ) as server_socket:

        server_socket.bind(("127.0.0.1", 0))

        port = server_socket.getsockname()[1]

    # Monta o endereco do servidor remoto
    agent_url = f"http://127.0.0.1:{port}"

    # Inicia o servidor em outro processo Python
    server_process = create_server_process(
        port=port,
        project_root=project_root,
    )

    try:

        # Aguarda a disponibilidade do servidor
        wait_for_server(
            process=server_process,
            agent_url=agent_url,
        )

        # Registra a ordem de execucao dos especialistas locais
        execution_order = []

        def implementer_node(state):

            execution_order.append("implementer")

            return {
                "plan": "Corrigir a validacao de entradas vazias",
                "patch": "Patch de teste produzido",
                "modified_files": ["src/validator.py"],
                "attempts": state["attempts"] + 1,
            }

        def tester_node(state):

            execution_order.append("tester")

            return {
                "test_results": [
                    ToolResult(
                        ok=True,
                        output="1 passed",
                        exit_code=0,
                    )
                ]
            }

        # Configura o Executor com o Investigator remoto
        executor = MultiAgentExecutor(
            llm=FakeLLM(),
            implementer_node=implementer_node,
            tester_node=tester_node,
            investigator_url=agent_url,
            workspace_id="workspace-http-process",
            investigator_timeout_seconds=30,
        )

        # Executa o grafo multiagente
        result = executor.execute(
            case=create_test_case(),
            budget=Budget(
                max_attempts=3,
                max_tool_calls=20,
                max_seconds=120,
                max_tokens=10000,
            ),
        )

        # Verifica o diagnostico recebido pela rede
        assert result["diagnosis"] == (
            "A causa do problema esta na validacao "
            "de entradas vazias"
        )

        # Verifica as evidencias recebidas
        assert len(result["findings"]) == 2

        assert (
            "Arquivo src/validator.py identificado"
            in result["findings"]
        )

        # Verifica a continuidade da orquestracao
        assert execution_order == [
            "implementer",
            "tester",
        ]

        # Verifica a implementacao produzida
        assert result["patch"] == "Patch de teste produzido"

        assert result["modified_files"] == [
            "src/validator.py"
        ]

        # Verifica os testes executados
        assert len(result["test_results"]) == 1
        assert result["test_results"][0].ok is True

        # Verifica o encerramento do Supervisor
        assert result["next_agent"] == "finish"

        # Verifica o Artifact recebido pelo cliente A2A
        assert "investigator" in result["agent_results"]

        assert (
            "workspace-http-process"
            in result["agent_results"]["investigator"]
        )

        # Verifica o controlador global
        snapshot = executor.budget_snapshot

        assert snapshot is not None

        assert snapshot.tool_calls == 1
        assert snapshot.attempts == 1

        assert result["tool_calls_used"] == 1

    finally:

        # Encerra o processo remoto mesmo se o teste falhar
        if server_process.poll() is None:

            server_process.terminate()

            try:
                server_process.wait(timeout=10)

            except subprocess.TimeoutExpired:

                server_process.kill()
                server_process.wait(timeout=5)

        assert server_process.poll() is not None
