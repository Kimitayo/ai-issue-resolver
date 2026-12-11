
"""
Testes automatizados do Investigador multiagente

Verifica
- Planejamento da investigação
- Pesquisa e leitura de arquivos
- Produção de diagnóstico
- Diagnóstico inconclusivo
- Controle do orçamento de ferramentas
- Proteção contra caminhos inválidos
- Tratamento de respostas inválidas do modelo
"""

import pytest

from src.common.schemas import IssueCase, Budget, ToolResult

from src.architectures.multi_agent.state import create_initial_state

from src.architectures.multi_agent.agents.investigator import (
    InvestigationPlan,
    InvestigationReport,
    create_investigator_node,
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

    def __init__(self, plan_response, report_response):
        self.responses = {
            InvestigationPlan: plan_response,
            InvestigationReport: report_response,
        }
        self.calls = {}

    def with_structured_output(self, schema):
        self.calls.setdefault(schema, [])

        return FakeStructuredModel(
            self.responses[schema],
            self.calls[schema],
        )


class FakeWorkspaceTools:
    """Simula as ferramentas de acesso ao repositório"""

    def __init__(self):
        self.calls = []
        self.read_paths = []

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
            output=f"Resultado encontrado para {query}",
        )

    def read_file(self, path):
        self.calls.append(f"read_file:{path}")
        self.read_paths.append(path)

        return ToolResult(
            ok=True,
            output="def process_data(items):\n    return items[0]",
        )

    def edit_file(self, path, content):
        raise AssertionError("O Investigador não pode editar arquivos")

    def run_tests(self, target=None):
        raise AssertionError("O Investigador não pode executar testes")

    def git_diff(self):
        raise AssertionError("O Investigador não pode consultar alterações")


def create_test_state(max_tool_calls=30):
    """Cria o estado inicial da investigação"""

    case = IssueCase(
        case_id="investigator-test-001",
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

    return create_initial_state(case, budget)


def create_valid_plan():
    """Produz um planejamento simulado"""

    return {
        "search_queries": ["process_data"],
        "files_to_read": ["src/core.py"],
        "reasoning": "A função mencionada deve ser investigada",
    }


def create_valid_report():
    """Produz um diagnóstico simulado"""

    return {
        "findings": [
            "A função acessa o primeiro elemento da lista",
            "Não existe validação para listas vazias",
        ],
        "diagnosis": "A função não trata corretamente listas vazias",
        "diagnosis_complete": True,
        "related_files": ["src/core.py"],
        "confidence": 0.95,
    }


def test_investigator_completes_investigation():
    """Verifica o fluxo completo de investigação"""

    llm = FakeLLM(
        create_valid_plan(),
        create_valid_report(),
    )

    tools = FakeWorkspaceTools()

    investigator = create_investigator_node(llm, tools)

    state = create_test_state()

    result = investigator(state)

    assert result["diagnosis"] == (
        "A função não trata corretamente listas vazias"
    )

    assert len(result["findings"]) >= 2

    assert result["tool_calls_used"] == 3

    assert result["last_error"] is None

    assert tools.calls == [
        "list_files",
        "search_code:process_data",
        "read_file:src/core.py",
    ]

    assert len(llm.calls[InvestigationPlan]) == 1
    assert len(llm.calls[InvestigationReport]) == 1


def test_investigator_preserves_incomplete_diagnosis():
    """Verifica o comportamento quando faltam evidências"""

    report = create_valid_report()
    report["diagnosis_complete"] = False

    llm = FakeLLM(
        create_valid_plan(),
        report,
    )

    tools = FakeWorkspaceTools()

    investigator = create_investigator_node(llm, tools)

    result = investigator(create_test_state())

    assert result["diagnosis"] == ""

    assert any(
        "inconclusiva" in finding.lower()
        for finding in result["findings"]
    )

    assert result["last_error"] is None


def test_investigator_stops_when_tool_budget_is_exhausted():
    """Verifica se o Investigador respeita o orçamento global"""

    llm = FakeLLM(
        create_valid_plan(),
        create_valid_report(),
    )

    tools = FakeWorkspaceTools()

    investigator = create_investigator_node(llm, tools)

    state = create_test_state(max_tool_calls=3)
    state["tool_calls_used"] = 3

    result = investigator(state)

    assert result["diagnosis"] == ""

    assert result["tool_calls_used"] == 3

    assert result["last_error"] == (
        "Orçamento de ferramentas esgotado"
    )

    assert tools.calls == []


def test_investigator_stops_tool_calls_at_budget_limit():
    """Verifica se novas ferramentas não são chamadas após atingir o limite"""

    llm = FakeLLM(
        create_valid_plan(),
        create_valid_report(),
    )

    tools = FakeWorkspaceTools()

    investigator = create_investigator_node(llm, tools)

    state = create_test_state(max_tool_calls=2)

    result = investigator(state)

    assert result["tool_calls_used"] == 2

    assert tools.calls == [
        "list_files",
        "search_code:process_data",
    ]

    assert "src/core.py" not in tools.read_paths

    assert result["diagnosis"] != ""


def test_investigator_rejects_unsafe_paths():
    """Verifica se caminhos que escapam do workspace são rejeitados"""

    plan = create_valid_plan()
    plan["search_queries"] = []
    plan["files_to_read"] = ["../../secret.py"]

    llm = FakeLLM(
        plan,
        create_valid_report(),
    )

    tools = FakeWorkspaceTools()

    investigator = create_investigator_node(llm, tools)

    result = investigator(create_test_state())

    assert tools.read_paths == []

    assert result["tool_calls_used"] == 1

    assert result["diagnosis"] != ""


def test_investigator_handles_invalid_model_response():
    """Verifica se respostas inválidas do modelo são tratadas"""

    llm = FakeLLM(
        {
            "search_queries": [],
            "files_to_read": [],
        },
        create_valid_report(),
    )

    tools = FakeWorkspaceTools()

    investigator = create_investigator_node(llm, tools)

    result = investigator(create_test_state())

    assert result["diagnosis"] == ""

    assert result["last_error"] is not None

    assert "Falha na investigação" in result["last_error"]

    assert result["tool_calls_used"] == 1

    assert len(llm.calls[InvestigationPlan]) == 1
    assert len(llm.calls[InvestigationReport]) == 0
