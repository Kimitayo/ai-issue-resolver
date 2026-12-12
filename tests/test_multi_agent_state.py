
"""
Testes automatizados do estado compartilhado da arquitetura multiagente.

Verifica:
- Inicialização do MultiAgentState.
- Preservação dos objetos IssueCase e Budget recebidos.
- Valores iniciais dos campos.
- Independência entre estados de execuções diferentes.
"""

from pathlib import Path

from src.common.schemas import IssueCase, Budget
from src.architectures.multi_agent.state import create_initial_state


def load_issue_case() -> IssueCase:
    """Carrega uma IssueCase válida a partir da fixture do projeto."""
    fixture_path = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "issue.json"
    )

    return IssueCase.model_validate_json(
        fixture_path.read_text(encoding="utf-8")
    )


def test_initial_state_preserves_received_objects():
    """Verifica se a issue e o orçamento recebidos são preservados."""
    case = load_issue_case()
    budget = Budget()

    state = create_initial_state(case, budget)

    assert state["case"] is case
    assert state["budget"] is budget


def test_initial_state_has_all_expected_fields():
    """Verifica se todos os campos do estado foram inicializados."""
    case = load_issue_case()
    budget = Budget()

    state = create_initial_state(case, budget)

    expected_fields = {
        "case",
        "budget",
        "findings",
        "diagnosis",
        "plan",
        "patch",
        "modified_files",
        "test_results",
        "attempts",
        "tool_calls_used",
        "last_error",
        "next_agent",
        "supervisor_reasoning",
        "agent_instruction",
        "agent_tasks",
        "agent_results",
    }

    assert set(state.keys()) == expected_fields


def test_initial_state_has_correct_default_values():
    """Verifica os valores iniciais dos campos."""
    state = create_initial_state(
        load_issue_case(),
        Budget()
    )

    assert state["findings"] == []
    assert state["diagnosis"] == ""
    assert state["plan"] == ""
    assert state["patch"] == ""
    assert state["modified_files"] == []
    assert state["test_results"] == []

    assert state["attempts"] == 0
    assert state["tool_calls_used"] == 0

    assert state["last_error"] is None
    assert state["next_agent"] is None

    assert state["agent_tasks"] == {}
    assert state["agent_results"] == {}


def test_initial_states_do_not_share_mutable_data():
    """Verifica se execuções diferentes possuem listas e dicionários independentes."""
    case = load_issue_case()
    budget = Budget()

    state_a = create_initial_state(case, budget)
    state_b = create_initial_state(case, budget)

    # Modifica os dados da primeira execução.
    state_a["findings"].append("Erro identificado")
    state_a["modified_files"].append("average.py")
    state_a["agent_tasks"]["task-001"] = "investigator"
    state_a["agent_results"]["task-001"] = "Diagnóstico concluído"

    # A segunda execução não deve ser afetada.
    assert state_b["findings"] == []
    assert state_b["modified_files"] == []
    assert state_b["agent_tasks"] == {}
    assert state_b["agent_results"] == {}


def test_initial_state_is_a_dictionary():
    """Verifica se o estado produzido é um dicionário Python."""
    state = create_initial_state(
        load_issue_case(),
        Budget()
    )

    assert isinstance(state, dict)
