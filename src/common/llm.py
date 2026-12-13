"""
Fábrica centralizada de modelos de linguagem.

Permite configurar o provedor, modelo, API Key e Base URL por argumentos.
Quando nenhum argumento é informado, utiliza as variáveis de ambiente,
mantendo compatibilidade com a execução pelo CLI e pelo benchmark.
"""

import os

from dotenv import load_dotenv

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic

from src.common.config import get_llm_model, get_llm_provider


def _get_api_key(provider: str) -> str:
    """Recupera a chave correspondente ao provedor pelas variáveis de ambiente."""

    generic_key = os.getenv("LLM_API_KEY", "").strip()
    if generic_key:
        return generic_key

    if provider == "google":
        key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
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

    if not key or not key.strip():
        raise ValueError(
            f"Não foi encontrada uma chave de API para '{provider}'. "
            "Configure LLM_API_KEY ou a variável específica do provedor."
        )

    return key.strip()


def _get_timeout() -> int:
    return int(os.getenv("LLM_TIMEOUT_SECONDS", "90"))


def _get_max_retries() -> int:
    return int(os.getenv("LLM_MAX_RETRIES", "2"))


def create_llm(
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
) -> BaseChatModel:
    """
    Cria o modelo de linguagem conforme a configuração recebida.

    Se provider/model/api_key/base_url forem omitidos, utiliza .env.
    Isso permite que o Streamlit passe as credenciais da sessão sem
    alterar os.environ globais do processo.
    """

    load_dotenv()

    provider = (provider or get_llm_provider()).strip().lower()
    model_name = (model or get_llm_model()).strip()

    if not model_name:
        raise ValueError("O identificador do modelo não pode ficar vazio.")

    if api_key is None:
        resolved_api_key = _get_api_key(provider)
    else:
        resolved_api_key = api_key.strip()

    if provider == "ollama" and not resolved_api_key:
        resolved_api_key = "ollama"

    if provider == "openai_compatible" and not resolved_api_key:
        raise ValueError(
            "Informe a API Key do provedor compatível com OpenAI."
        )

    if provider not in {"ollama"} and not resolved_api_key:
        raise ValueError(f"A API Key para '{provider}' não foi informada.")

    configured_base_url = (
        base_url
        if base_url is not None
        else os.getenv("LLM_BASE_URL", "")
    )
    configured_base_url = configured_base_url.strip()

    timeout = _get_timeout()
    max_retries = _get_max_retries()

    if provider == "google":
        return ChatGoogleGenerativeAI(
            model=model_name,
            api_key=resolved_api_key,
            timeout=timeout,
            max_retries=max_retries,
        )

    if provider == "openai":
        return ChatOpenAI(
            model=model_name,
            api_key=resolved_api_key,
            timeout=timeout,
            max_retries=max_retries,
        )

    if provider == "anthropic":
        return ChatAnthropic(
            model=model_name,
            api_key=resolved_api_key,
            timeout=timeout,
            max_retries=max_retries,
        )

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
            "api_key": resolved_api_key,
            "base_url": "https://openrouter.ai/api/v1",
            "timeout": timeout,
            "max_retries": max_retries,
        }
        if headers:
            kwargs["default_headers"] = headers

        return ChatOpenAI(**kwargs)

    if provider == "ollama":
        configured_base_url = (
            configured_base_url or "http://localhost:11434/v1"
        )
        return ChatOpenAI(
            model=model_name,
            api_key=resolved_api_key,
            base_url=configured_base_url,
            timeout=timeout,
            max_retries=max_retries,
        )

    if provider == "openai_compatible":
        if not configured_base_url:
            raise ValueError(
                "Defina a Base URL para utilizar um provedor "
                "compatível com a API OpenAI."
            )

        return ChatOpenAI(
            model=model_name,
            api_key=resolved_api_key,
            base_url=configured_base_url,
            timeout=timeout,
            max_retries=max_retries,
        )

    raise ValueError(f"Provedor não suportado: {provider}")


def apply_request_limits(
    llm: BaseChatModel,
    max_output_tokens: int,
    timeout_seconds: int,
) -> BaseChatModel:
    """
    Aplica limites de saída e tempo conforme o adaptador utilizado.
    Google usa max_output_tokens; os demais adaptadores usam max_tokens.
    """

    if not hasattr(llm, "model_copy"):
        return llm

    provider = get_llm_provider()
    token_field = "max_output_tokens" if provider == "google" else "max_tokens"

    updates = {
        token_field: max(1, int(max_output_tokens)),
        "timeout": max(1, int(timeout_seconds)),
        "max_retries": 1,
    }

    return llm.model_copy(update=updates)
