
"""
Testes automatizados do Testador multiagente

Verifica
- Execução dos testes públicos
- Registro de resultados aprovados
- Registro de resultados reprovados
- Ausência de patch
- Orçamento de ferramentas esgotado
- Rejeição de caminhos inseguros
- Tratamento de falhas de execução
- Rejeição de resultados incompatíveis
- Validação do código de saída
"""

import pytest

from src.common.schemas import IssueCase, Budget, ToolResult

from src.architectures.multi_agent.state import create_initial_state

from src.architectures.multi_agent.agents.tester import (
    create_tester_node,
)


class FakeWorkspaceTools:
    """Simula as ferramentas do workspace"""

    def __init__(self, result=None, should_raise=False):
        self.result = result or ToolResult(
            ok=True,
            output="5 passed",
            exit_code=0,
        )

        self.should_raise = should_raise
        self.calls = []

    def list_files(self):
        raise AssertionError("O Testador não precisa listar arquivos")

    def read_file(self, path):
        raise AssertionError("O Testador não precisa ler arquivos")

    def search_code(self, query):
        raise AssertionError("O Testador não precisa pesquisar código")

    def edit_file(self, path, content):
        raise AssertionError("O Testador não pode modificar arquivos")

    def run_tests(self, target=None):
        self.calls.append(target)

        if self.should_raise:
            raise RuntimeError("Falha simulada na execução")

        return self.result

    def git_diff(self):
        raise AssertionError("O Testador não precisa consultar o diff")


def create_test_state(max_tool_calls=30):
    """Cria um estado inicial para os testes"""

    case = IssueCase(
        case_id="tester-test-001",
        repository="owner/repository",
        issue_number=1,
        title="Function fails with empty lists",
        description="The process_data function fails with empty lists",
        base_commit="a" * 40,
        python_version="3.12",
        seed=42,
        selection_reason="Automated test",
    )

    budget = Budget(
        max_attempts=3,
        max_tool_calls=max_tool_calls,
        max_seconds=300,
        max_tokens=40000,
    )

    state = create_initial_state(case, budget)

    state["diagnosis"] = "A função não trata listas vazias"
    state["patch"] = "Patch de correção"

    return state


def test_tester_executes_public_tests():
    """Verifica a execução normal dos testes públicos"""

    tools = FakeWorkspaceTools()

    tester = create_tester_node(tools)

    state = create_test_state()

    result = tester(state)

    assert len(result["test_results"]) == 1

    assert result["test_results"][0].ok is True

    assert result["test_results"][0].output == "5 passed"

    assert result["tool_calls_used"] == 1

    assert result["last_error"] is None

    assert tools.calls == [None]


def test_tester_records_failed_tests():
    """Verifica se falhas dos testes são registradas"""

    tools = FakeWorkspaceTools(
        result=ToolResult(
            ok=False,
            output="4 passed, 1 failed",
            error="AssertionError",
            exit_code=1,
        )
    )

    tester = create_tester_node(tools)

    result = tester(create_test_state())

    assert result["test_results"][0].ok is False

    assert result["test_results"][0].output == "4 passed, 1 failed"

    assert result["last_error"] is not None

    assert "AssertionError" in result["last_error"]

    assert result["tool_calls_used"] == 1


def test_tester_rejects_missing_patch():
    """Verifica se o Testador exige uma implementação"""

    tools = FakeWorkspaceTools()

    tester = create_tester_node(tools)

    state = create_test_state()
    state["patch"] = ""

    result = tester(state)

    assert result["test_results"][0].ok is False

    assert "Não existe um patch" in result["last_error"]

    assert tools.calls == []

    assert "tool_calls_used" not in result


def test_tester_respects_tool_budget():
    """Verifica se o Testador respeita o orçamento global"""

    tools = FakeWorkspaceTools()

    tester = create_tester_node(tools)

    state = create_test_state(max_tool_calls=2)
    state["tool_calls_used"] = 2

    result = tester(state)

    assert result["test_results"][0].ok is False

    assert "Orçamento global" in result["last_error"]

    assert result["tool_calls_used"] == 2

    assert tools.calls == []


def test_tester_rejects_unsafe_target():
    """Verifica se caminhos inseguros são rejeitados"""

    tools = FakeWorkspaceTools()

    with pytest.raises(ValueError):
        create_tester_node(
            tools,
            target="../../outside",
        )

    assert tools.calls == []


def test_tester_accepts_specific_test_target():
    """Verifica se o Testador aceita um alvo específico"""

    tools = FakeWorkspaceTools()

    tester = create_tester_node(
        tools,
        target="tests/test_core.py",
    )

    result = tester(create_test_state())

    assert result["test_results"][0].ok is True

    assert tools.calls == ["tests/test_core.py"]


def test_tester_handles_execution_exception():
    """Verifica o tratamento de falhas na ferramenta"""

    tools = FakeWorkspaceTools(should_raise=True)

    tester = create_tester_node(tools)

    result = tester(create_test_state())

    assert result["test_results"][0].ok is False

    assert "RuntimeError" in result["test_results"][0].error

    assert "Falha na execução" in result["last_error"]

    assert result["tool_calls_used"] == 1


def test_tester_rejects_incompatible_tool_result():
    """Verifica se resultados incompatíveis são rejeitados"""

    tools = FakeWorkspaceTools()
    tools.result = "5 passed"

    tester = create_tester_node(tools)

    result = tester(create_test_state())

    assert result["test_results"][0].ok is False

    assert "TypeError" in result["test_results"][0].error

    assert result["tool_calls_used"] == 1


def test_tester_rejects_success_with_nonzero_exit_code():
    """Verifica a consistência entre sucesso e código de saída"""

    tools = FakeWorkspaceTools(
        result=ToolResult(
            ok=True,
            output="Testes executados",
            exit_code=1,
        )
    )

    tester = create_tester_node(tools)

    result = tester(create_test_state())

    assert result["test_results"][0].ok is False

    assert result["test_results"][0].exit_code == 1

    assert result["last_error"] is not None

    assert result["tool_calls_used"] == 1
