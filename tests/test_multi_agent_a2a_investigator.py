
"""
Testes automatizados do servidor A2A Investigator

Verifica:
- Validacao dos contratos de mensagens
- Execucao de tarefas A2A
- Devolucao de artifacts estruturados
- Tratamento de mensagens invalidas
- Cancelamento de tarefas
- Criacao do servidor HTTP
"""

import asyncio

from types import SimpleNamespace

import pytest

from a2a.helpers import (
    get_data_parts,
    new_data_message,
    new_text_message,
)

# IMPORTANTE:
# As mensagens enviadas ao servidor devem possuir ROLE_USER.
from a2a.types import Role

from starlette.applications import Starlette

from src.common.schemas import Budget, IssueCase

from src.architectures.multi_agent.budget import BudgetSnapshot

from src.architectures.multi_agent.a2a.messages import (
    InvestigatorTaskRequest,
)

from src.architectures.multi_agent.a2a.investigator_executor import (
    InvestigatorA2AExecutor,
    InvestigatorRuntime,
)

from src.architectures.multi_agent.a2a.investigator_server import (
    create_investigator_server,
)

from src.architectures.multi_agent.a2a import investigator_executor as executor_module


def create_case():
    """Cria uma issue ficticia para os testes"""

    return IssueCase(
        case_id="case-001",
        repository="owner/repository",
        issue_number=1,
        title="Corrigir validacao",
        description="A validacao apresenta um comportamento incorreto",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Caso criado para testes",
    )


def create_request():
    """Cria uma tarefa de investigacao"""

    return InvestigatorTaskRequest(
        workspace_id="workspace-001",
        case=create_case(),
        budget=Budget(),
        findings=[],
        last_error=None,
        agent_instruction="Investigue a causa do problema",
    )


class FakeController:
    """Simula o controlador de orçamento"""

    def snapshot(self):
        return BudgetSnapshot(
            attempts=0,
            tool_calls=2,
            input_tokens=500,
            output_tokens=150,
            elapsed_seconds=1.5,
            exhausted_reason=None,
        )


class FakeEventQueue:
    """Simula a fila de eventos A2A"""

    def __init__(self):
        self.events = []

    async def enqueue_event(self, event):
        self.events.append(event)


class FakeTaskUpdater:
    """Simula as atualizacoes do ciclo de vida A2A"""

    instances = []

    def __init__(self, event_queue, task_id, context_id):
        self.event_queue = event_queue
        self.task_id = task_id
        self.context_id = context_id
        self.started = False
        self.completed = False
        self.failed_message = None
        self.cancelled = False
        self.artifacts = []

        self.__class__.instances.append(self)

    async def start_work(self, message=None):
        self.started = True

    async def add_artifact(self, parts, **kwargs):
        self.artifacts.append({
            "parts": parts,
            "metadata": kwargs,
        })

    async def complete(self, message=None):
        self.completed = True

    async def failed(self, message=None):
        self.failed_message = message

    async def cancel(self, message=None):
        self.cancelled = True


@pytest.fixture(autouse=True)
def reset_updater():
    FakeTaskUpdater.instances.clear()


def test_executor_runs_investigation_and_returns_artifact(monkeypatch):

    monkeypatch.setattr(
        executor_module,
        "TaskUpdater",
        FakeTaskUpdater,
    )

    request = create_request()

    def fake_node(state):

        assert state["case"].case_id == "case-001"
        assert state["agent_instruction"] == "Investigue a causa do problema"

        return {
            "findings": [
                "Funcao de validacao identificada",
                "Condicao incorreta encontrada",
            ],
            "diagnosis": "A validacao utiliza uma condicao incorreta",
            "last_error": None,
        }

    def runtime_factory(received_request):

        assert received_request.workspace_id == "workspace-001"

        return InvestigatorRuntime(
            node=fake_node,
            controller=FakeController(),
        )

    executor = InvestigatorA2AExecutor(
        runtime_factory=runtime_factory,
    )

    # A mensagem representa uma requisicao enviada pelo Supervisor
    message = new_data_message(
        request.model_dump(mode="json"),
        media_type="application/json",
        role=Role.ROLE_USER,
    )

    context = SimpleNamespace(
        message=message,
        current_task=None,
    )

    event_queue = FakeEventQueue()

    asyncio.run(
        executor.execute(context, event_queue)
    )

    updater = FakeTaskUpdater.instances[-1]

    assert updater.started is True
    assert updater.completed is True
    assert updater.failed_message is None

    assert len(updater.artifacts) == 1

    artifact_data = get_data_parts(
        updater.artifacts[0]["parts"]
    )[0]

    assert artifact_data["status"] == "completed"
    assert artifact_data["case_id"] == "case-001"

    assert artifact_data["diagnosis"] == (
        "A validacao utiliza uma condicao incorreta"
    )

    assert artifact_data["tool_calls_used"] == 2
    assert artifact_data["input_tokens"] == 500


def test_executor_rejects_invalid_message(monkeypatch):

    monkeypatch.setattr(
        executor_module,
        "TaskUpdater",
        FakeTaskUpdater,
    )

    executor = InvestigatorA2AExecutor(
        runtime_factory=lambda request: None,
    )

    # Mesmo uma mensagem invalida deve simular uma requisicao de usuario
    message = new_text_message(
        "Mensagem sem dados estruturados",
        role=Role.ROLE_USER,
    )

    context = SimpleNamespace(
        message=message,
        current_task=None,
    )

    event_queue = FakeEventQueue()

    asyncio.run(
        executor.execute(context, event_queue)
    )

    updater = FakeTaskUpdater.instances[-1]

    assert updater.started is True
    assert updater.completed is False
    assert updater.failed_message is not None


def test_executor_supports_task_cancellation(monkeypatch):

    monkeypatch.setattr(
        executor_module,
        "TaskUpdater",
        FakeTaskUpdater,
    )

    executor = InvestigatorA2AExecutor(
        runtime_factory=lambda request: None,
    )

    task = SimpleNamespace(
        id="task-001",
        context_id="context-001",
    )

    context = SimpleNamespace(
        current_task=task,
    )

    event_queue = FakeEventQueue()

    asyncio.run(
        executor.cancel(context, event_queue)
    )

    updater = FakeTaskUpdater.instances[-1]

    assert updater.cancelled is True


def test_request_rejects_unknown_fields():

    payload = create_request().model_dump(mode="json")
    payload["unexpected_field"] = "nao permitido"

    with pytest.raises(Exception):
        InvestigatorTaskRequest.model_validate(payload)


def test_investigator_server_is_created():

    app = create_investigator_server(
        runtime_factory=lambda request: None,
    )

    assert isinstance(app, Starlette)
    assert len(app.routes) >= 2
