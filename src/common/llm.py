
"""
Fábrica centralizada de modelos de linguagem.

Responsabilidades:
- Identificar o provedor configurado.
- Recuperar o identificador do modelo.
- Validar as credenciais.
- Instanciar o adaptador LangChain correspondente.
- Aplicar limites de tokens e tempo de execução.

Todos os agentes e arquiteturas devem utilizar create_llm().
"""

import os

from dotenv import load_dotenv

from langchain_core.language_models.chat_models import BaseChatModel

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic

from src.common.config import (
    get_llm_model,
    get_llm_provider,
)


def _get_api_key(provider: str) -> str:
    """Recupera a chave correspondente ao provedor."""

    generic_key = os.getenv("LLM_API_KEY", "").strip()

    if generic_key:
        return generic_key

    if provider == "google":
        key = (
            os.getenv("GOOGLE_API_KEY")
            or os.getenv("GEMINI_API_KEY")
        )

    elif provider == "openai":
        key = os.getenv("OPENAI_API_KEY")

    elif provider == "anthropic":
        key = os.getenv("ANTHROPIC_API_KEY")

    elif provider == "openrouter":
        key = os.getenv("OPENROUTER_API_KEY")

    elif provider == "ollama":
        return "ollama"

    elif provider == "openai_compatible":
        key = os.getenv("OPENAI_API_KEY")

    else:
        raise ValueError(f"Provedor desconhecido: {provider}")

    if not key:
        raise ValueError(
            f"Não foi encontrada uma chave de API para {provider}. "
            "Configure a variável correspondente no arquivo .env."
        )

    return key.strip()


def _get_timeout() -> int:
    return int(os.getenv("LLM_TIMEOUT_SECONDS", "90"))


def _get_max_retries() -> int:
    return int(os.getenv("LLM_MAX_RETRIES", "2"))


def create_llm() -> BaseChatModel:
    """
    Cria um modelo de linguagem conforme a configuração.

    Provedores:
    - Google Gemini
    - OpenAI
    - Anthropic
    - OpenRouter
    - OpenAI Compatible
    - Ollama
    """

    load_dotenv()

    provider = get_llm_provider()
    model_name = get_llm_model()

    api_key = _get_api_key(provider)

    timeout = _get_timeout()
    max_retries = _get_max_retries()

    # --------------------------------------------------------
    # GOOGLE GEMINI
    # --------------------------------------------------------

    if provider == "google":

        return ChatGoogleGenerativeAI(
            model=model_name,
            api_key=api_key,
            timeout=timeout,
            max_retries=max_retries,
        )

    # --------------------------------------------------------
    # OPENAI
    # --------------------------------------------------------

    if provider == "openai":

        return ChatOpenAI(
            model=model_name,
            api_key=api_key,
            timeout=timeout,
            max_retries=max_retries,
        )

    # --------------------------------------------------------
    # ANTHROPIC
    # --------------------------------------------------------

    if provider == "anthropic":

        return ChatAnthropic(
            model=model_name,
            api_key=api_key,
            timeout=timeout,
            max_retries=max_retries,
        )

    # --------------------------------------------------------
    # OPENROUTER
    # --------------------------------------------------------

    if provider == "openrouter":

        headers = {}

        site_url = os.getenv("OPENROUTER_SITE_URL", "").strip()
        app_name = os.getenv("OPENROUTER_APP_NAME", "").strip()

        if site_url:
            headers["HTTP-Referer"] = site_url

        if app_name:
            headers["X-Title"] = app_name

        kwargs = {
            "model": model_name,
            "api_key": api_key,
            "base_url": "https://openrouter.ai/api/v1",
            "timeout": timeout,
            "max_retries": max_retries,
        }

        if headers:
            kwargs["default_headers"] = headers

        return ChatOpenAI(**kwargs)

    # --------------------------------------------------------
    # OLLAMA
    # --------------------------------------------------------

    if provider == "ollama":

        base_url = os.getenv(
            "LLM_BASE_URL",
            "http://localhost:11434/v1",
        )

        return ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
        )

    # --------------------------------------------------------
    # OUTROS PROVEDORES COMPATÍVEIS COM OPENAI
    # --------------------------------------------------------

    if provider == "openai_compatible":

        base_url = os.getenv("LLM_BASE_URL", "").strip()

        if not base_url:
            raise ValueError(
                "Defina LLM_BASE_URL para utilizar um provedor "
                "compatível com a API OpenAI."
            )

        return ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
        )

    raise ValueError(
        f"Não existe implementação para o provedor: {provider}"
    )


def apply_request_limits(
    llm: BaseChatModel,
    max_output_tokens: int,
    timeout_seconds: int,
) -> BaseChatModel:
    """
    Aplica limites de saída e tempo conforme o adaptador.

    O Google utiliza max_output_tokens.
    OpenAI, Anthropic e adaptadores OpenAI-compatible utilizam max_tokens.
    """

    if not hasattr(llm, "model_copy"):
        return llm

    provider = get_llm_provider()

    token_field = (
        "max_output_tokens"
        if provider == "google"
        else "max_tokens"
    )

    updates = {
        token_field: max(1, int(max_output_tokens)),
        "timeout": max(1, int(timeout_seconds)),
        "max_retries": 1,
    }

    return llm.model_copy(update=updates)
