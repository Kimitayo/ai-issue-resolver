
"""
Agente Testador da arquitetura multiagente

Responsabilidades
- Executar os testes públicos do repositório
- Verificar o resultado da implementação
- Registrar evidências da execução
- Atualizar os resultados dos testes no estado compartilhado
- Respeitar o orçamento global de ferramentas

O Testador não modifica arquivos
O Testador não acessa testes privados ou rubricas do Evaluator
"""

from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Any

from src.common.contracts import WorkspaceTools
from src.common.schemas import ToolResult

from src.architectures.multi_agent.state import MultiAgentState


def _safe_test_target(target: str | None) -> bool:
    """
    Verifica se o alvo dos testes é um caminho relativo seguro
    """

    if target is None:
        return True

    if not target or "\\" in target or ":" in target:
        return False

    parsed = PurePosixPath(target.strip())

    return (
        bool(parsed.parts)
        and not parsed.is_absolute()
        and all(part not in ("", ".", "..") for part in parsed.parts)
    )


def create_tester_node(
    tools: WorkspaceTools,
    target: str | None = None,
) -> Callable[[MultiAgentState], dict[str, Any]]:
    """
    Cria o nó do Testador com as ferramentas do workspace injetadas
    """

    # Valida o caminho dos testes quando um alvo específico for informado
    if not _safe_test_target(target):
        raise ValueError("Caminho de testes inválido")

    def tester_node(
        state: MultiAgentState,
    ) -> dict[str, Any]:
        """
        Executa os testes públicos da implementação atual
        """

        budget = state["budget"]
        calls_used = state["tool_calls_used"]

        # Verifica se existe uma implementação para testar
        if not state["patch"].strip():
            error_message = (
                "Não existe um patch disponível para executar os testes"
            )

            return {
                "test_results": [
                    ToolResult(
                        ok=False,
                        error=error_message,
                    )
                ],
                "last_error": error_message,
            }

        # Verifica se o orçamento global permite executar os testes
        if calls_used >= budget.max_tool_calls:
            error_message = (
                "Orçamento global de chamadas de ferramentas esgotado"
            )

            return {
                "test_results": [
                    ToolResult(
                        ok=False,
                        error=error_message,
                    )
                ],
                "last_error": error_message,
                "tool_calls_used": calls_used,
            }

        # Registra a chamada antes de executar a ferramenta
        calls_used += 1

        try:
            # Executa os testes públicos no workspace
            result = tools.run_tests(target)

            # Verifica se a ferramenta respeitou o contrato
            if not isinstance(result, ToolResult):
                raise TypeError(
                    "A ferramenta run_tests retornou um resultado incompatível"
                )

            # Verifica a consistência do código de saída
            if result.ok and result.exit_code not in (None, 0):
                result = ToolResult(
                    ok=False,
                    output=result.output,
                    error=(
                        result.error
                        or "Os testes retornaram código de saída diferente de zero"
                    ),
                    exit_code=result.exit_code,
                )

        except Exception as exc:

            # Converte falhas de execução em resultados estruturados
            result = ToolResult(
                ok=False,
                error=f"{type(exc).__name__}: {exc}",
            )

        # Registra a situação dos testes
        if result.ok:
            last_error = None
        else:
            # Preserva detalhes da falha para o Supervisor
            failure_details = result.error or result.output

            last_error = (
                f"Falha na execução dos testes públicos: "
                f"{failure_details or 'Erro não detalhado'}"
            )

        # Atualiza o estado compartilhado
        return {
            "test_results": [result],
            "tool_calls_used": calls_used,
            "last_error": last_error,
        }

    return tester_node
