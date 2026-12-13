
"""Configurações compartilhadas do AI Issue Resolver."""

import os

from dotenv import load_dotenv

from .schemas import Budget


PYTHON_VERSION = "3.12"
DEFAULT_SEED = 42

DEFAULT_BUDGET = Budget(
    max_attempts=3,
    max_tool_calls=30,
    max_seconds=600,
    max_tokens=200000,
)

ISSUE_STATE = "open"

MAX_FILE_CHARS = 50_000
MAX_OBSERVATION_CHARS = 6_000


# Provedores aceitos pelo sistema.
SUPPORTED_LLM_PROVIDERS = {
    "google",
    "openai",
    "anthropic",
    "openrouter",
    "openai_compatible",
    "ollama",
}

# Apelidos aceitos na configuração.
PROVIDER_ALIASES = {
    "gemini": "google",
    "claude": "anthropic",
    "openai-compatible": "openai_compatible",
}


def get_llm_provider() -> str:
    """Recupera e valida o provedor configurado."""

    load_dotenv()

    provider = os.getenv("LLM_PROVIDER", "google").strip().lower()

    provider = PROVIDER_ALIASES.get(provider, provider)

    if provider not in SUPPORTED_LLM_PROVIDERS:
        raise ValueError(
            f"Provedor '{provider}' não suportado. "
            f"Opções: {sorted(SUPPORTED_LLM_PROVIDERS)}"
        )

    return provider


def get_llm_model() -> str:
    """Recupera o identificador do modelo."""

    load_dotenv()

    model = os.getenv("LLM_MODEL", "").strip()

    if not model or model.lower() == "python":
        raise ValueError(
            "Defina LLM_MODEL com o identificador real do modelo de IA."
        )

    return model


def get_llm_identifier() -> str:
    """
    Retorna provedor e modelo juntos.

    Isso permite registrar corretamente qual combinação
    foi utilizada em cada experimento.
    """

    return f"{get_llm_provider()}::{get_llm_model()}"
