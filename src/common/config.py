"""Configuração comum; modelo obrigatório somente para chamadas reais ao LLM."""
import os
from .schemas import Budget

PYTHON_VERSION = '3.12'
DEFAULT_SEED = 42
# 200k tokens / 600 s: calibrado em 2026-12-13 para repositório real (psf/requests), onde 40k/300 s
# esgotava as três arquiteturas antes de qualquer patch; vale igual para todas
DEFAULT_BUDGET = Budget(max_attempts=3, max_tool_calls=30,
                        max_seconds=600, max_tokens=200000)
ISSUE_STATE = 'open'


def get_llm_model() -> str:
    model = os.getenv('LLM_MODEL', '').strip()
    if not model or model.lower() == 'python':
        raise ValueError('Defina LLM_MODEL com o identificador real do modelo de IA')
    return model
