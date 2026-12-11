
"""
Fábrica centralizada de modelos de linguagem

Responsabilidades
- Carregar as variáveis de ambiente
- Recuperar o modelo configurado
- Validar a chave de API
- Criar e disponibilizar o modelo para os agentes
"""

import os

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

from src.common.config import get_llm_model


def create_llm() -> ChatGoogleGenerativeAI:
    """
    Cria uma instância do modelo de linguagem configurado
    """

    # Carrega as variáveis definidas no arquivo .env
    load_dotenv()

    # Recupera o identificador do modelo definido na configuração
    model_name = get_llm_model()

    # Recupera a chave de API do Google
    api_key = (
        os.getenv("GOOGLE_API_KEY")
        or os.getenv("GEMINI_API_KEY")
    )

    # Impede a inicialização sem uma chave de API
    if not api_key:
        raise ValueError(
            "Defina GOOGLE_API_KEY ou GEMINI_API_KEY no arquivo .env"
        )

    # Inicializa o modelo utilizando a integração do LangChain
    llm = ChatGoogleGenerativeAI(
        model=model_name,
        api_key=api_key,
    )

    return llm
