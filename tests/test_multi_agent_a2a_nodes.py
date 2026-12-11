
"""
Testes do adaptador A2A entre o Investigator e o LangGraph

Verifica:
- Criacao do no remoto
- Envio dos dados da issue
- Compartilhamento do orcamento restante
- Recebimento do diagnostico
- Atualizacao do estado compartilhado
- Sincronizacao do consumo remoto
- Bloqueio quando o orcamento acaba
"""

import pytest

from src.common.schemas import Budget, IssueCase

from src.architectures.multi_agent.state import (
    create_initial_state,
)

from src.architectures.multi_agent.budget import (
    BudgetController,
    BudgetExceededError,
)

from src.architectures.multi_agent.a2a.messages import (
    InvestigatorTaskResult,
)

from src.architectures.multi_agent.a2a.nodes import (
    create_a2a_investigator_node,
)

def create_case():
    return IssueCase(
        case_id="case-001",
        repository="owner/repository",
        issue_number=1,
        title="Corrigir validacao",
        description="A validacao apresenta comportamento incorreto",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Teste automatizado",
    )

class FakeClient:
    """Simula o cliente A2A sem realizar comunicacao HTTP"""

    def __init__(self, result):
        self.result = result
        self.request = None

    def send_task(
        self,
        request,
        response_model,
        artifact_name,
    ):
        self.request = request

        assert artifact_name == "investigation_result"
        assert response_model is InvestigatorTaskResult

        return self.result

def create_result(
    status="completed",
    diagnosis="A funcao utiliza uma condicao incorreta",
):
    return InvestigatorTaskResult(
        case_id="case-001",
        workspace_id="workspace-001",
        findings=[
            "Evidencia anterior",
            "Condicao incorreta identificada",
        ],
        diagnosis=diagnosis,
        status=status,
        tool_calls_used=2,
        input_tokens=20,
        output_tokens=10,
        elapsed_seconds=2.0,
        exhausted_reason=None,
        last_error=None,
    )

def test_a2a_node_sends_request_and_updates_state():

    budget = Budget(
        max_attempts=4,
        max_tool_calls=20,
        max_seconds=300,
        max_tokens=1000,
    )

    controller = BudgetController(budget)

    # Simula consumo anterior do Supervisor e de outros agentes
    controller.record_attempt()

    for _ in range(3):
        controller.record_tool_call()

    controller.record_llm_usage(
        input_tokens=100,
        output_tokens=50,
    )

    state = create_initial_state(
        case=create_case(),
        budget=budget,
    )

    state["attempts"] = 1
    state["tool_calls_used"] = 3
    state["findings"] = ["Evidencia anterior"]
    state["last_error"] = "Erro anterior"

    fake_client = FakeClient(create_result())

    # Injeta o cliente simulado
    def client_factory(agent_url, timeout):
        assert agent_url == "http://127.0.0.1:8101"
        assert timeout > 0
        return fake_client

    node = create_a2a_investigator_node(
        agent_url="http://127.0.0.1:8101",
        workspace_id="workspace-001",
        controller=controller,
        client_factory=client_factory,
    )

    updates = node(state)

    # Verifica os dados enviados ao servidor remoto
    request = fake_client.request

    assert request.workspace_id == "workspace-001"
    assert request.case.case_id == "case-001"
    assert request.findings == ["Evidencia anterior"]
    assert request.last_error == "Erro anterior"

    # Verifica o compartilhamento do orçamento restante
    assert request.budget.max_attempts == 3
    assert request.budget.max_tool_calls == 17
    assert request.budget.max_tokens == 850
    assert 1 <= request.budget.max_seconds <= 300

    # Verifica a atualização do estado
    assert updates["diagnosis"] == (
        "A funcao utiliza uma condicao incorreta"
    )

    assert len(updates["findings"]) == 2
    assert updates["last_error"] is None

    assert updates["tool_calls_used"] == 5

    assert "investigator" in updates["agent_results"]

    # Verifica a sincronização do orçamento global
    snapshot = controller.snapshot()

    assert snapshot.attempts == 1
    assert snapshot.tool_calls == 5
    assert snapshot.input_tokens == 120
    assert snapshot.output_tokens == 60

def test_a2a_node_clears_incomplete_diagnosis():

    budget = Budget()
    controller = BudgetController(budget)

    state = create_initial_state(
        case=create_case(),
        budget=budget,
    )

    fake_client = FakeClient(
        create_result(
            status="incomplete",
            diagnosis="Diagnostico ainda inconclusivo",
        )
    )

    node = create_a2a_investigator_node(
        agent_url="http://127.0.0.1:8101",
        workspace_id="workspace-001",
        controller=controller,
        client_factory=lambda url, timeout: fake_client,
    )

    updates = node(state)

    assert updates["diagnosis"] == ""
    assert updates["findings"]
    assert updates["last_error"] is None

def test_a2a_node_rejects_exhausted_budget():

    budget = Budget(max_tool_calls=1)
    controller = BudgetController(budget)

    # Esgota o orçamento antes da delegação
    controller.record_tool_call()

    state = create_initial_state(
        case=create_case(),
        budget=budget,
    )

    def forbidden_client_factory(url, timeout):
        pytest.fail("O cliente nao deveria ser inicializado")

    node = create_a2a_investigator_node(
        agent_url="http://127.0.0.1:8101",
        workspace_id="workspace-001",
        controller=controller,
        client_factory=forbidden_client_factory,
    )

    with pytest.raises(BudgetExceededError):
        node(state)

def test_budget_controller_records_remote_exhaustion():

    controller = BudgetController(Budget())

    controller.record_remote_usage(
        tool_calls=2,
        input_tokens=100,
        output_tokens=50,
        exhausted_reason="max_tokens",
    )

    snapshot = controller.snapshot()

    assert snapshot.tool_calls == 2
    assert snapshot.input_tokens == 100
    assert snapshot.output_tokens == 50
    assert snapshot.exhausted_reason == "max_tokens"

def test_a2a_node_rejects_empty_workspace():

    controller = BudgetController(Budget())

    with pytest.raises(ValueError):
        create_a2a_investigator_node(
            agent_url="http://127.0.0.1:8101",
            workspace_id="",
            controller=controller,
        )