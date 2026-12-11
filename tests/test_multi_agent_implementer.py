
"""
Testes automatizados do Implementador multiagente

Verifica
- Planejamento da implementação
- Geração de alterações estruturadas
- Aplicação das alterações no workspace
- Registro do patch e dos arquivos modificados
- Controle de tentativas
- Controle do orçamento de ferramentas
- Rejeição de caminhos inseguros
- Rejeição de arquivos não autorizados
- Tratamento de respostas inválidas
- Separação entre implementação e testes
"""

import pytest

from src.common.schemas import IssueCase, Budget, ToolResult

from src.architectures.multi_agent.state import create_initial_state

from src.architectures.multi_agent.agents.implementer import (
    ImplementationPlan,
    ImplementationProposal,
    create_implementer_node,
)


class FakeStructuredModel:
    """Simula uma chamada de modelo com saída estruturada"""

    def __init__(self, response, calls):
        self.response = response
        self.calls = calls

    def invoke(self, messages):
        self.calls.append(messages)
        return self.response


class FakeLLM:
    """Simula o modelo de linguagem"""

    def __init__(self, plan_response, implementation_response):
        self.responses = {
            ImplementationPlan: plan_response,
            ImplementationProposal: implementation_response,
        }
        self.calls = {}

    def with_structured_output(self, schema):
        self.calls.setdefault(schema, [])

        return FakeStructuredModel(
            self.responses[schema],
            self.calls[schema],
        )


class FakeWorkspaceTools:
    """Simula as ferramentas do workspace"""

    def __init__(self):
        self.calls = []
        self.modified_files = {}
        self.edit_should_fail = False

    def list_files(self):
        self.calls.append("list_files")

        return ToolResult(
            ok=True,
            output="src/core.py\nsrc/utils.py\ntests/test_core.py",
        )

    def search_code(self, query):
        self.calls.append(f"search_code:{query}")

        return ToolResult(
            ok=True,
            output=f"Trecho encontrado para {query}",
        )

    def read_file(self, path):
        self.calls.append(f"read_file:{path}")

        return ToolResult(
            ok=True,
            output="def process_data(items):\n    return items[0]",
        )

    def edit_file(self, path, content):
        self.calls.append(f"edit_file:{path}")

        if self.edit_should_fail:
            return ToolResult(
                ok=False,
                error="Falha simulada ao modificar arquivo",
            )

        self.modified_files[path] = content

        return ToolResult(
            ok=True,
            output=f"Arquivo {path} atualizado",
        )

    def run_tests(self, target=None):
        self.calls.append("run_tests")

        raise AssertionError(
            "O Implementador não pode executar testes"
        )

    def git_diff(self):
        self.calls.append("git_diff")

        return ToolResult(
            ok=True,
            output="--- a/src/core.py\n+++ b/src/core.py\n- return items[0]\n+ return items[0] if items else None",
        )


def create_test_state(max_tool_calls=30):
    """Cria um estado inicial para os testes"""

    case = IssueCase(
        case_id="implementer-test-001",
        repository="owner/repository",
        issue_number=1,
        title="Function fails with empty lists",
        description="The process_data function fails when receiving an empty list",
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

    state["diagnosis"] = (
        "A função não trata corretamente listas vazias"
    )

    state["findings"] = [
        "A função acessa o primeiro elemento da lista",
        "Não existe validação para listas vazias",
    ]

    state["agent_instruction"] = (
        "Implemente uma correção para listas vazias"
    )

    return state


def create_valid_plan():
    """Produz um planejamento simulado"""

    return {
        "search_queries": ["process_data"],
        "files_to_read": ["src/core.py"],
        "reasoning": "A função process_data precisa ser corrigida",
    }


def create_valid_proposal():
    """Produz uma implementação simulada"""

    return {
        "summary": "Adicionada validação para listas vazias",
        "changes": [
            {
                "path": "src/core.py",
                "content": (
                    "def process_data(items):\n"
                    "    return items[0] if items else None\n"
                ),
                "rationale": "Evitar acesso ao primeiro elemento de uma lista vazia",
            }
        ],
    }


def create_implementer(llm=None, tools=None):
    """Cria o Implementador com dependências simuladas"""

    llm = llm or FakeLLM(
        create_valid_plan(),
        create_valid_proposal(),
    )

    tools = tools or FakeWorkspaceTools()

    return create_implementer_node(llm, tools), llm, tools


def test_implementer_completes_implementation():
    """Verifica o fluxo completo de implementação"""

    implementer, llm, tools = create_implementer()

    result = implementer(create_test_state())

    assert result["attempts"] == 1

    assert result["tool_calls_used"] == 5

    assert result["patch"] != ""

    assert "src/core.py" in result["modified_files"]

    assert result["test_results"] == []

    assert result["last_error"] is None

    assert "src/core.py" in tools.modified_files

    assert "run_tests" not in tools.calls

    assert len(llm.calls[ImplementationPlan]) == 1

    assert len(llm.calls[ImplementationProposal]) == 1


def test_implementer_rejects_missing_diagnosis():
    """Verifica se o Implementador exige um diagnóstico"""

    implementer, llm, tools = create_implementer()

    state = create_test_state()
    state["diagnosis"] = ""

    result = implementer(state)

    assert result["last_error"] == (
        "Não é possível implementar sem diagnóstico"
    )

    assert result.get("attempts") is None

    assert tools.calls == []


def test_implementer_respects_attempt_limit():
    """Verifica se o Implementador respeita o limite de tentativas"""

    implementer, llm, tools = create_implementer()

    state = create_test_state()
    state["attempts"] = 3

    result = implementer(state)

    assert result["last_error"] == (
        "Limite de tentativas de implementação atingido"
    )

    assert tools.calls == []


def test_implementer_rejects_unsafe_paths():
    """Verifica se caminhos inseguros são rejeitados"""

    plan = create_valid_plan()
    plan["search_queries"] = []
    plan["files_to_read"] = ["../../outside.py"]

    llm = FakeLLM(
        plan,
        create_valid_proposal(),
    )

    tools = FakeWorkspaceTools()

    implementer, _, _ = create_implementer(llm, tools)

    result = implementer(create_test_state())

    assert result["attempts"] == 0

    assert tools.modified_files == {}

    assert result["last_error"] is not None

    assert "Nenhum arquivo válido" in result["last_error"]


def test_implementer_rejects_files_not_read():
    """Verifica se o Implementador não modifica arquivos não autorizados"""

    proposal = {
        "summary": "Alteração não autorizada",
        "changes": [
            {
                "path": "src/utils.py",
                "content": "def other_function():\n    return None",
                "rationale": "Teste de segurança",
            }
        ],
    }

    llm = FakeLLM(
        create_valid_plan(),
        proposal,
    )

    tools = FakeWorkspaceTools()

    implementer, _, _ = create_implementer(llm, tools)

    result = implementer(create_test_state())

    assert result["attempts"] == 0

    assert tools.modified_files == {}

    assert "não autorizado" in result["last_error"].lower()


def test_implementer_respects_tool_budget():
    """Verifica se o Implementador respeita o orçamento de ferramentas"""

    implementer, llm, tools = create_implementer()

    state = create_test_state(max_tool_calls=2)

    result = implementer(state)

    assert result["tool_calls_used"] == 1

    assert result["attempts"] == 0

    assert tools.calls == ["list_files"]

    assert tools.modified_files == {}

    assert result["last_error"] is not None


def test_implementer_handles_edit_failure():
    """Verifica o tratamento de falha ao modificar um arquivo"""

    tools = FakeWorkspaceTools()
    tools.edit_should_fail = True

    implementer, _, _ = create_implementer(tools=tools)

    result = implementer(create_test_state())

    assert result["attempts"] == 1

    assert result.get("modified_files", []) == []

    assert "Falha simulada" in result["last_error"]

    assert "git_diff" not in tools.calls


def test_implementer_handles_invalid_plan():
    """Verifica se um planejamento inválido é rejeitado"""

    invalid_plan = {
        "search_queries": [],
        "files_to_read": [],
    }

    llm = FakeLLM(
        invalid_plan,
        create_valid_proposal(),
    )

    tools = FakeWorkspaceTools()

    implementer, _, _ = create_implementer(llm, tools)

    result = implementer(create_test_state())

    assert result["attempts"] == 0

    assert result["last_error"] is not None

    assert "Falha na implementação" in result["last_error"]

    assert tools.modified_files == {}


def test_implementer_clears_previous_test_results():
    """Verifica se os resultados de testes anteriores são descartados"""

    implementer, _, _ = create_implementer()

    state = create_test_state()

    state["test_results"] = [
        ToolResult(
            ok=False,
            error="Falha da implementação anterior",
            exit_code=1,
        )
    ]

    result = implementer(state)

    assert result["test_results"] == []

    assert result["attempts"] == 1
