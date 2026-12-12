
"""
Contratos das mensagens A2A da arquitetura multiagente

Responsabilidades
- Definir os dados enviados ao Investigator
- Definir os dados devolvidos pelo Investigator
- Validar mensagens recebidas pela rede
- Padronizar os resultados das tarefas
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.common.schemas import Budget, IssueCase


class InvestigatorTaskRequest(BaseModel):
    """Representa uma tarefa enviada ao Investigator"""

    model_config = ConfigDict(extra="forbid")

    # Identifica o workspace compartilhado
    workspace_id: str = Field(min_length=1)

    # Dados da issue investigada
    case: IssueCase

    # Saldo restante do orçamento para esta tarefa
    budget: Budget

    # Evidencias produzidas em investigacoes anteriores
    findings: list[str] = Field(default_factory=list)

    # Erro anterior que pode orientar a investigacao
    last_error: str | None = None

    # Instrucao especifica enviada pelo Supervisor
    agent_instruction: str = ""


class InvestigatorTaskResult(BaseModel):
    """Representa o resultado devolvido pelo Investigator"""

    model_config = ConfigDict(extra="forbid")

    # Identificacao da execucao
    case_id: str
    workspace_id: str

    # Resultado da investigacao
    findings: list[str]
    diagnosis: str

    # Estado da tarefa
    status: Literal[
        "completed",
        "incomplete",
        "failed",
        "budget_exceeded",
    ]

    # Consumo desta tarefa, nao o consumo acumulado
    tool_calls_used: int = Field(ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    elapsed_seconds: float = Field(ge=0)

    # Informacoes sobre falhas e limites
    exhausted_reason: str | None = None
    last_error: str | None = None
