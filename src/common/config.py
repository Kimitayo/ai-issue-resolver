"""Configuração comum; modelo obrigatório somente para chamadas reais ao LLM."""
import os
from .schemas import Budget

PYTHON_VERSION = '3.12'
DEFAULT_SEED = 42
DEFAULT_BUDGET = Budget(max_attempts=3, max_tool_calls=30,
                        max_seconds=300, max_tokens=40000)
ISSUE_STATE = 'open'


def get_llm_model() -> str:
    model = os.getenv('LLM_MODEL', '').strip()
    if not model or model.lower() == 'python':
        raise ValueError('Defina LLM_MODEL com o identificador real do modelo de IA')
    return model
