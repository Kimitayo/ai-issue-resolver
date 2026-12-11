
"""
Definicao dos Agent Cards da arquitetura multiagente

Responsabilidades
- Identificar os agentes especialistas
- Declarar suas capacidades
- Definir suas Skills
- Declarar os formatos de entrada e saida
- Configurar os endpoints A2A
"""

import os
from urllib.parse import urlparse

from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
)

AGENT_VERSION = "1.0.0"
A2A_PROTOCOL_VERSION = "1.0"

def resolve_agent_url(environment_variable: str, default: str) -> str:
    """Recupera e valida o endereco de um agente"""

    url = os.getenv(environment_variable, default).strip().rstrip("/")
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(
            f"URL invalida para o agente: {environment_variable}"
        )

    return url

def create_agent_card(
    name: str,
    description: str,
    url: str,
    skill: AgentSkill,
) -> AgentCard:
    """Cria um Agent Card utilizando o SDK oficial"""

    return AgentCard(
        name=name,
        description=description,
        version=AGENT_VERSION,

        # Formatos de entrada e saida aceitos pelo agente
        default_input_modes=["application/json"],
        default_output_modes=["application/json"],

        # Comunicacao sincrona inicialmente, sem streaming
        capabilities=AgentCapabilities(
            streaming=False,
        ),

        # Interface de comunicacao pelo protocolo JSON-RPC
        supported_interfaces=[
            AgentInterface(
                protocol_binding="JSONRPC",
                url=url,
                protocol_version=A2A_PROTOCOL_VERSION,
            )
        ],

        # Capacidades especificas do agente
        skills=[skill],
    )

def create_investigator_skill() -> AgentSkill:
    """Define a capacidade de investigacao"""

    return AgentSkill(
        id="investigate_issue",
        name="Issue Investigation",
        description=(
            "Inspects the issue and repository, identifies relevant "
            "files, root causes and supporting evidence. "
            "Does not modify repository files."
        ),
        tags=[
            "issue-investigation",
            "repository-analysis",
            "root-cause",
        ],
        examples=[
            '{"case_id":"case-001","instruction":"Investigate the issue"}'
        ],
        input_modes=["application/json"],
        output_modes=["application/json"],
    )

def create_implementer_skill() -> AgentSkill:
    """Define a capacidade de implementacao"""

    return AgentSkill(
        id="implement_issue",
        name="Issue Implementation",
        description=(
            "Implements a solution based on the investigation and "
            "implementation plan. Modifies authorized files in the "
            "shared workspace and returns the resulting patch."
        ),
        tags=[
            "code-implementation",
            "patch-generation",
            "repository-editing",
        ],
        examples=[
            '{"case_id":"case-001","instruction":"Implement the proposed fix"}'
        ],
        input_modes=["application/json"],
        output_modes=["application/json"],
    )

def create_tester_skill() -> AgentSkill:
    """Define a capacidade de testes"""

    return AgentSkill(
        id="test_issue_patch",
        name="Patch Testing",
        description=(
            "Executes public tests against the current shared workspace "
            "and reports structured results. Does not modify source files "
            "or access private evaluation tests."
        ),
        tags=[
            "test-execution",
            "regression-testing",
            "validation",
        ],
        examples=[
            '{"case_id":"case-001","instruction":"Run public tests"}'
        ],
        input_modes=["application/json"],
        output_modes=["application/json"],
    )

def create_agent_cards() -> dict[str, AgentCard]:
    """Cria os Agent Cards dos tres especialistas"""

    # Recupera os enderecos configurados para os servidores
    investigator_url = resolve_agent_url(
        "A2A_INVESTIGATOR_URL",
        "http://127.0.0.1:8101",
    )

    implementer_url = resolve_agent_url(
        "A2A_IMPLEMENTER_URL",
        "http://127.0.0.1:8102",
    )

    tester_url = resolve_agent_url(
        "A2A_TESTER_URL",
        "http://127.0.0.1:8103",
    )

    # Registra os tres agentes e suas respectivas capacidades
    return {
        "investigator": create_agent_card(
            name="Issue Investigator",
            description=(
                "Specialist responsible for investigating repository "
                "issues and identifying root causes"
            ),
            url=investigator_url,
            skill=create_investigator_skill(),
        ),

        "implementer": create_agent_card(
            name="Issue Implementer",
            description=(
                "Specialist responsible for implementing code changes "
                "in the shared repository workspace"
            ),
            url=implementer_url,
            skill=create_implementer_skill(),
        ),

        "tester": create_agent_card(
            name="Issue Tester",
            description=(
                "Specialist responsible for executing public tests "
                "and validating implementation results"
            ),
            url=tester_url,
            skill=create_tester_skill(),
        ),
    }