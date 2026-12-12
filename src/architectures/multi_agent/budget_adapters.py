
"""
Adaptadores para integrar o controlador global de orçamento

Responsabilidades
- Contabilizar chamadas às ferramentas
- Compartilhar o controlador entre os especialistas
- Interceptar chamadas aos modelos de linguagem
- Registrar tokens utilizados pelos modelos
"""

from inspect import Parameter, signature
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult
from langchain_core.runnables.config import merge_configs

from src.common.contracts import WorkspaceTools
from src.common.schemas import ToolResult

from src.architectures.multi_agent.budget import BudgetController


def _valid_token_count(value: Any) -> int | None:
    """Valida uma quantidade de tokens"""

    if (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value >= 0
    ):
        return value

    return None


class TokenUsageCallback(BaseCallbackHandler):
    """Captura o consumo de tokens informado pelo modelo"""

    def __init__(self, controller: BudgetController):
        self.controller = controller

    def on_llm_end(
        self,
        response: LLMResult,
        **kwargs: Any,
    ) -> None:

        input_tokens = None
        output_tokens = None

        # Recupera o consumo informado nas mensagens
        for group in response.generations or []:
            for generation in group:

                message = getattr(generation, "message", None)
                usage = getattr(message, "usage_metadata", None)

                if not isinstance(usage, dict):
                    continue

                current_input = _valid_token_count(
                    usage.get("input_tokens")
                )

                current_output = _valid_token_count(
                    usage.get("output_tokens")
                )

                if current_input is not None:
                    input_tokens = (
                        (input_tokens or 0) + current_input
                    )

                if current_output is not None:
                    output_tokens = (
                        (output_tokens or 0) + current_output
                    )

        # Tenta recuperar o uso informado pelo provedor
        llm_output = response.llm_output or {}

        token_usage = (
            llm_output.get("token_usage")
            or llm_output.get("usage")
        )

        if isinstance(token_usage, dict):

            if input_tokens is None:
                input_tokens = _valid_token_count(
                    token_usage.get(
                        "prompt_tokens",
                        token_usage.get("input_tokens"),
                    )
                )

            if output_tokens is None:
                output_tokens = _valid_token_count(
                    token_usage.get(
                        "completion_tokens",
                        token_usage.get("output_tokens"),
                    )
                )

        # Registra o consumo no controlador compartilhado
        if input_tokens is not None or output_tokens is not None:
            self.controller.record_llm_usage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )


class BudgetedRunnable:
    """Adapta uma chamada ao modelo para respeitar o orçamento"""

    def __init__(
        self,
        runnable: Any,
        controller: BudgetController,
    ):
        self.runnable = runnable
        self.controller = controller

    def invoke(
        self,
        input: Any,
        config: Any = None,
        **kwargs: Any,
    ) -> Any:

        # Verifica se ainda existe orçamento para chamar o modelo
        self.controller.ensure_can_start_llm()

        # Prepara o callback de contabilização
        callback = TokenUsageCallback(self.controller)

        # Verifica se o Runnable aceita configuração de callbacks
        try:
            parameters = signature(
                self.runnable.invoke
            ).parameters.values()

            supports_config = any(
                parameter.name == "config"
                or parameter.kind == Parameter.VAR_KEYWORD
                for parameter in parameters
            )

        except (TypeError, ValueError):
            supports_config = True

        # Executa normalmente objetos simplificados usados nos testes
        if not supports_config:
            return self.runnable.invoke(input, **kwargs)

        # Acrescenta o callback sem descartar configurações anteriores
        merged_config = merge_configs(
            config,
            {"callbacks": [callback]},
        )

        return self.runnable.invoke(
            input,
            config=merged_config,
            **kwargs,
        )


class BudgetedLLM:
    """Adaptador do modelo de linguagem"""

    def __init__(
        self,
        llm: Any,
        controller: BudgetController,
    ):
        self.llm = llm
        self.controller = controller

    def with_structured_output(
        self,
        schema: Any,
        *args: Any,
        **kwargs: Any,
    ) -> BudgetedRunnable:

        # Configura a saída estruturada original
        runnable = self.llm.with_structured_output(
            schema,
            *args,
            **kwargs,
        )

        # Envolve a chamada com controle de orçamento
        return BudgetedRunnable(
            runnable=runnable,
            controller=self.controller,
        )


class BudgetedWorkspaceTools:
    """Adaptador das ferramentas do workspace"""

    def __init__(
        self,
        tools: WorkspaceTools,
        controller: BudgetController,
    ):
        self.tools = tools
        self.controller = controller

    def _call(
        self,
        operation,
        *args: Any,
    ) -> ToolResult:

        # Registra a chamada antes de executar a operação
        self.controller.record_tool_call()

        return operation(*args)

    def list_files(self) -> ToolResult:
        return self._call(self.tools.list_files)

    def read_file(self, path: str) -> ToolResult:
        return self._call(self.tools.read_file, path)

    def search_code(self, query: str) -> ToolResult:
        return self._call(self.tools.search_code, query)

    def edit_file(
        self,
        path: str,
        content: str,
    ) -> ToolResult:
        return self._call(
            self.tools.edit_file,
            path,
            content,
        )

    def run_tests(
        self,
        target: str | None = None,
    ) -> ToolResult:
        return self._call(self.tools.run_tests, target)

    def git_diff(self) -> ToolResult:
        return self._call(self.tools.git_diff)
