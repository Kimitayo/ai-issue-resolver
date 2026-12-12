
"""
Testes automatizados do cliente A2A

Verifica
- Envio de mensagens estruturadas
- Utilizacao do Agent Card
- Recuperacao de artifacts
- Validacao das respostas
- Tratamento de tarefas com falha
- Tratamento de artifacts ausentes
- Validacao dos enderecos
"""

import pytest

from a2a.helpers import (
    get_data_parts,
    new_data_artifact,
)

from a2a.types import (
    Role,
    StreamResponse,
    Task,
    TaskState,
    TaskStatus,
)

from src.common.schemas import Budget, IssueCase

from src.architectures.multi_agent.a2a.messages import (
    InvestigatorTaskRequest,
    InvestigatorTaskResult,
)

from src.architectures.multi_agent.a2a.client import (
    A2AAgentClient,
    A2AClientError,
)

from src.architectures.multi_agent.a2a import client as client_module


def create_request():

    case = IssueCase(
        case_id="case-001",
        repository="owner/repository",
        issue_number=1,
        title="Corrigir validacao",
        description="Validacao incorreta",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Teste automatizado",
    )

    return InvestigatorTaskRequest(
        workspace_id="workspace-001",
        case=case,
        budget=Budget(),
        agent_instruction="Investigue o problema",
    )


def create_result():

    return InvestigatorTaskResult(
        case_id="case-001",
        workspace_id="workspace-001",
        findings=["Condicao incorreta encontrada"],
        diagnosis="A funcao utiliza uma condicao incorreta",
        status="completed",
        tool_calls_used=2,
        input_tokens=500,
        output_tokens=150,
        elapsed_seconds=1.5,
    )


class FakeA2AClient:

    def __init__(self, task):
        self.task = task
        self.closed = False
        self.received_request = None

    async def send_message(self, request):

        self.received_request = request

        yield StreamResponse(
            task=self.task,
        )

    async def close(self):
        self.closed = True


def create_task(result=None, status=TaskState.TASK_STATE_COMPLETED):

    artifacts = []

    if result is not None:
        artifacts.append(
            new_data_artifact(
                name="investigation_result",
                data=result,
                media_type="application/json",
            )
        )

    return Task(
        id="task-001",
        context_id="context-001",
        status=TaskStatus(state=status),
        artifacts=artifacts,
    )


def configure_fake_client(monkeypatch, task):

    fake_client = FakeA2AClient(task)

    captured = {}

    async def fake_create_client(agent, client_config):

        captured["agent"] = agent
        captured["config"] = client_config

        return fake_client

    monkeypatch.setattr(
        client_module,
        "create_client",
        fake_create_client,
    )

    return fake_client, captured


def test_client_sends_task_and_receives_result(monkeypatch):

    result_data = create_result().model_dump(mode="json")

    task = create_task(result_data)

    fake_client, captured = configure_fake_client(
        monkeypatch,
        task,
    )

    client = A2AAgentClient(
        agent_url="http://localhost:8101",
    )

    result = client.send_task(
        request=create_request(),
        response_model=InvestigatorTaskResult,
        artifact_name="investigation_result",
    )

    assert result.case_id == "case-001"
    assert result.status == "completed"
    assert result.tool_calls_used == 2

    assert captured["agent"] == "http://localhost:8101"
    assert captured["config"].streaming is False

    assert fake_client.closed is True

    assert (
        fake_client.received_request.message.role
        == Role.ROLE_USER
    )

    payload = get_data_parts(
        fake_client.received_request.message.parts
    )[0]

    assert payload["workspace_id"] == "workspace-001"


def test_client_rejects_failed_task(monkeypatch):

    task = create_task(
        status=TaskState.TASK_STATE_FAILED,
    )

    configure_fake_client(monkeypatch, task)

    client = A2AAgentClient(
        agent_url="http://localhost:8101",
    )

    with pytest.raises(A2AClientError, match="FAILED"):

        client.send_task(
            request=create_request(),
            response_model=InvestigatorTaskResult,
            artifact_name="investigation_result",
        )


def test_client_rejects_missing_artifact(monkeypatch):

    task = create_task()

    configure_fake_client(monkeypatch, task)

    client = A2AAgentClient(
        agent_url="http://localhost:8101",
    )

    with pytest.raises(A2AClientError, match="artifact"):

        client.send_task(
            request=create_request(),
            response_model=InvestigatorTaskResult,
            artifact_name="investigation_result",
        )


def test_client_rejects_invalid_artifact_schema(monkeypatch):

    task = create_task({
        "case_id": "case-001",
        "status": "completed",
    })

    configure_fake_client(monkeypatch, task)

    client = A2AAgentClient(
        agent_url="http://localhost:8101",
    )

    with pytest.raises(A2AClientError, match="contrato"):

        client.send_task(
            request=create_request(),
            response_model=InvestigatorTaskResult,
            artifact_name="investigation_result",
        )


def test_client_rejects_invalid_url():

    with pytest.raises(ValueError):

        A2AAgentClient(
            agent_url="endereco-invalido",
        )


def test_client_rejects_invalid_timeout():

    with pytest.raises(ValueError):

        A2AAgentClient(
            agent_url="http://localhost:8101",
            timeout_seconds=0,
        )
