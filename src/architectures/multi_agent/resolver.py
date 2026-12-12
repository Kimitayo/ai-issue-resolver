
"""
Resolvedor da arquitetura multiagente

Responsabilidades
- Implementar o contrato Resolver
- Receber a issue, as ferramentas e o orçamento
- Configurar o Investigator local ou remoto
- Instanciar o Executor multiagente
- Executar o grafo LangGraph
- Recuperar as métricas do BudgetSnapshot
- Consolidar os resultados dos especialistas
- Produzir um ResolutionResult padronizado
"""

from time import perf_counter

from langchain_core.language_models.chat_models import BaseChatModel

from src.common.contracts import Resolver, WorkspaceTools

from src.common.schemas import (
    IssueCase,
    Budget,
    Metrics,
    ResolutionResult,
)

from src.architectures.multi_agent.executor import MultiAgentExecutor


class MultiAgentResolver(Resolver):
    """Implementa a arquitetura multiagente como um Resolver."""

    def __init__(
        self,
        llm: BaseChatModel,
        recursion_limit: int = 50,
        investigator_url: str | None = None,
        workspace_id: str | None = None,
        investigator_timeout_seconds: float = 120,
    ):

        # Valida o limite de recursão
        if recursion_limit <= 0:
            raise ValueError(
                "O limite de recursão deve ser positivo"
            )

        # URL e workspace devem ser informados juntos
        if (investigator_url is None) != (workspace_id is None):
            raise ValueError(
                "investigator_url e workspace_id devem ser "
                "informados juntos"
            )

        # Valida os dados do Investigator remoto
        if investigator_url is not None:

            if not investigator_url.strip():
                raise ValueError(
                    "O endereço do Investigator é obrigatório"
                )

            if not workspace_id or not workspace_id.strip():
                raise ValueError(
                    "O workspace_id é obrigatório"
                )

            investigator_url = investigator_url.strip().rstrip("/")
            workspace_id = workspace_id.strip()

        if investigator_timeout_seconds <= 0:
            raise ValueError(
                "O timeout do Investigator deve ser positivo"
            )

        # Configurações gerais
        self.llm = llm
        self.recursion_limit = recursion_limit

        # Configurações de comunicação A2A
        self.investigator_url = investigator_url
        self.workspace_id = workspace_id
        self.investigator_timeout_seconds = (
            investigator_timeout_seconds
        )

    def resolve(
        self,
        case: IssueCase,
        tools: WorkspaceTools,
        budget: Budget,
    ) -> ResolutionResult:
        """Executa a arquitetura multiagente e devolve o resultado."""

        # Inicia a medição externa do tempo
        start_time = perf_counter()

        # Prepara as dependências do Executor
        executor_kwargs = {
            "llm": self.llm,
            "tools": tools,
            "recursion_limit": self.recursion_limit,
        }

        # Adiciona a configuração A2A quando disponível
        if self.investigator_url is not None:

            executor_kwargs.update({
                "investigator_url": self.investigator_url,
                "workspace_id": self.workspace_id,
                "investigator_timeout_seconds": (
                    self.investigator_timeout_seconds
                ),
            })

        # Instancia o Executor
        executor = MultiAgentExecutor(
            **executor_kwargs
        )

        # Executa os especialistas por meio do LangGraph
        state = executor.execute(
            case=case,
            budget=budget,
        )

        # Calcula o tempo externo
        elapsed_time = perf_counter() - start_time

        # Recupera o snapshot produzido pelo Executor
        snapshot = getattr(executor, "budget_snapshot", None)

        # Utiliza as métricas centralizadas quando disponíveis
        if snapshot is not None:

            attempts = snapshot.attempts
            tool_calls = snapshot.tool_calls
            input_tokens = snapshot.input_tokens
            output_tokens = snapshot.output_tokens
            latency = snapshot.elapsed_seconds
            exhausted_reason = snapshot.exhausted_reason

        else:

            # Mantém compatibilidade com executores sem snapshot
            attempts = state.get("attempts", 0)
            tool_calls = state.get("tool_calls_used", 0)
            input_tokens = None
            output_tokens = None
            latency = elapsed_time
            exhausted_reason = None

        # Recupera os resultados dos especialistas
        diagnosis = state.get("diagnosis", "")
        findings = state.get("findings", [])
        patch = state.get("patch", "")
        modified_files = state.get("modified_files", [])
        test_results = state.get("test_results", [])
        last_error = state.get("last_error")

        # Consolida o diagnóstico e as evidências
        diagnosis_sections = []

        if diagnosis.strip():
            diagnosis_sections.append(diagnosis.strip())

        if findings:

            findings_text = "\n".join(
                f"- {finding}" for finding in findings
            )

            diagnosis_sections.append(
                f"Evidências da investigação:\n{findings_text}"
            )

        # Registra os resultados dos testes públicos
        if test_results:

            test_report = []

            for index, result in enumerate(test_results, start=1):

                status = "APROVADO" if result.ok else "REPROVADO"

                details = result.output.strip()

                if result.error:
                    details += f"\nErro: {result.error}"

                test_report.append(
                    f"Teste {index}: {status}\n{details}"
                )

            diagnosis_sections.append(
                "Relatorio dos testes publicos:\n"
                + "\n\n".join(test_report)
            )

        # Registra falhas e ocorrências
        if last_error:
            diagnosis_sections.append(
                f"Ocorrências da execução:\n{last_error}"
            )

        # Registra o motivo de esgotamento do orçamento
        if exhausted_reason:
            diagnosis_sections.append(
                f"Orçamento esgotado: {exhausted_reason}"
            )

        # Consolida o diagnóstico final
        final_diagnosis = (
            "\n\n".join(diagnosis_sections)
            or "A arquitetura multiagente nao produziu um diagnostico"
        )

        # Identifica o esgotamento do orçamento
        budget_exceeded = (
            exhausted_reason is not None
            or latency >= budget.max_seconds
            or tool_calls >= budget.max_tool_calls
            or (
                last_error is not None
                and "orçamento" in last_error.casefold()
            )
        )

        # Verifica se o limite de tentativas foi atingido
        attempts_exhausted = attempts >= budget.max_attempts

        # Determina o status da resolução
        if budget_exceeded:
            status = "budget_exceeded"

        elif patch.strip() or attempts_exhausted:
            status = "candidate"

        else:
            status = "failed"

        # Registra os indicadores reais da execução
        metrics = Metrics(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_seconds=latency,
            cost_usd=None,
            tool_calls=tool_calls,
        )

        # Remove arquivos duplicados
        unique_modified_files = tuple(
            dict.fromkeys(modified_files)
        )

        # Monta o resultado conforme o contrato compartilhado
        return ResolutionResult(
            case_id=case.case_id,
            architecture="multi_agent",
            diagnosis=final_diagnosis,
            patch=patch,
            modified_files=unique_modified_files,
            attempts=attempts,
            status=status,
            metrics=metrics,
        )
