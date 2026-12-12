
"""
Cliente de comunicacao A2A da arquitetura multiagente

Responsabilidades
- Descobrir agentes por meio dos Agent Cards
- Enviar tarefas estruturadas aos especialistas
- Receber respostas pelo protocolo A2A
- Recuperar artifacts produzidos pelos agentes
- Validar os resultados recebidos
- Tratar falhas de comunicacao e timeouts
"""

import asyncio

from typing import TypeVar
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError

from a2a.client import ClientConfig, create_client

from a2a.helpers import (
    get_data_parts,
    get_message_text,
    new_data_message,
)

from a2a.types import (
    Role,
    SendMessageRequest,
    TaskState,
)


# Define o tipo de resposta validada pelo cliente
ResponseT = TypeVar("ResponseT", bound=BaseModel)


class A2AClientError(RuntimeError):
    """Indica uma falha durante a comunicacao A2A"""


class A2AAgentClient:
    """Responsavel por enviar tarefas e receber resultados dos agentes"""

    def __init__(
        self,
        agent_url: str,
        timeout_seconds: float = 120,
    ):
        # Valida o endereco do agente
        parsed = urlparse(agent_url)

        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Endereco A2A invalido")

        if timeout_seconds <= 0:
            raise ValueError("O timeout deve ser positivo")

        self.agent_url = agent_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    async def asend_task(
        self,
        request: BaseModel,
        response_model: type[ResponseT],
        artifact_name: str,
    ) -> ResponseT:
        """Envia uma tarefa e aguarda seu resultado estruturado"""

        # Descobre o agente e cria o cliente usando seu Agent Card
        client = await create_client(
            self.agent_url,
            client_config=ClientConfig(
                streaming=False,
            ),
        )

        try:

            # Converte o contrato de entrada para JSON
            payload = request.model_dump(mode="json")

            # Cria uma mensagem enviada pelo Supervisor
            message = new_data_message(
                payload,
                media_type="application/json",
                role=Role.ROLE_USER,
            )

            # Monta a requisicao oficial do protocolo
            send_request = SendMessageRequest(
                message=message,
            )

            # Envia a tarefa e aguarda a resposta
            task = None
            response_message = ""

            async for event in client.send_message(send_request):

                if event.HasField("task"):
                    task = event.task

                elif event.HasField("message"):
                    response_message = get_message_text(
                        event.message
                    )

            # Verifica se o agente devolveu uma tarefa
            if task is None:
                raise A2AClientError(
                    "O agente nao devolveu uma tarefa A2A"
                    + (
                        f": {response_message}"
                        if response_message
                        else ""
                    )
                )

            # Verifica se a tarefa foi concluida
            if task.status.state != TaskState.TASK_STATE_COMPLETED:

                status = TaskState.Name(task.status.state)

                details = ""

                if task.status.HasField("message"):
                    details = get_message_text(
                        task.status.message
                    )

                raise A2AClientError(
                    f"A tarefa A2A terminou com status {status}"
                    + (f": {details}" if details else "")
                )

            # Recupera o artifact esperado
            matching_artifacts = [
                artifact
                for artifact in task.artifacts
                if artifact.name == artifact_name
            ]

            if len(matching_artifacts) != 1:
                raise A2AClientError(
                    f"Esperado exatamente um artifact: {artifact_name}"
                )

            # Recupera os dados estruturados do artifact
            data_parts = get_data_parts(
                matching_artifacts[0].parts
            )

            if len(data_parts) != 1:
                raise A2AClientError(
                    "O artifact deve conter exatamente um Data Part"
                )

            if not isinstance(data_parts[0], dict):
                raise A2AClientError(
                    "O resultado recebido nao e um objeto JSON"
                )

            # Valida a resposta utilizando o schema esperado
            try:
                return response_model.model_validate(
                    data_parts[0]
                )

            except ValidationError as exc:
                raise A2AClientError(
                    "O resultado recebido nao respeita o contrato esperado"
                ) from exc

        finally:

            # Libera os recursos HTTP utilizados pelo cliente
            await client.close()

    def send_task(
        self,
        request: BaseModel,
        response_model: type[ResponseT],
        artifact_name: str,
    ) -> ResponseT:
        """Disponibiliza a chamada A2A para nos sincronizados do LangGraph"""

        # Verifica se ja existe um event loop ativo
        try:
            asyncio.get_running_loop()

        except RuntimeError:
            pass

        else:
            raise RuntimeError(
                "Utilize asend_task em ambientes com event loop ativo"
            )

        # Executa a comunicacao assincrona com limite de tempo
        try:
            return asyncio.run(
                asyncio.wait_for(
                    self.asend_task(
                        request=request,
                        response_model=response_model,
                        artifact_name=artifact_name,
                    ),
                    timeout=self.timeout_seconds,
                )
            )

        except TimeoutError as exc:
            raise A2AClientError(
                "Tempo limite da comunicacao A2A excedido"
            ) from exc
