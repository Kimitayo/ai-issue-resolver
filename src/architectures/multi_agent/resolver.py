
"""
Resolvedor da arquitetura multiagente

Responsabilidades
- Implementar o contrato Resolver
- Receber a issue, as ferramentas e o orçamento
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
    """
    Implementa a arquitetura multiagente como um Resolver do sistema
    """

    def __init__(
        self,
        llm: BaseChatModel,
        recursion_limit: int = 50,
    ):
        # Valida o limite de recursao
        if recursion_limit <= 0:
            raise ValueError("O limite de recursao deve ser positivo")

        # Armazena o modelo e as configuracoes de execucao
        self.llm = llm
        self.recursion_limit = recursion_limit

    def resolve(
        self,
        case: IssueCase,
        tools: WorkspaceTools,
        budget: Budget,
    ) -> ResolutionResult:
        """
        Executa a arquitetura multiagente e devolve o resultado padronizado
        """

        # Inicia a medicao externa do tempo de execucao
        start_time = perf_counter()

        # Instancia o Executor com as dependencias recebidas
        executor = MultiAgentExecutor(
            llm=self.llm,
            tools=tools,
            recursion_limit=self.recursion_limit,
        )

        # Executa os especialistas por meio do grafo LangGraph
        state = executor.execute(
            case=case,
            budget=budget,
        )

        # Calcula o tempo externo como alternativa de medicao
        elapsed_time = perf_counter() - start_time

        # Recupera o snapshot produzido pelo Executor
        snapshot = getattr(executor, "budget_snapshot", None)

        # Utiliza as metricas centralizadas quando disponiveis
        if snapshot is not None:

            attempts = snapshot.attempts
            tool_calls = snapshot.tool_calls
            input_tokens = snapshot.input_tokens
            output_tokens = snapshot.output_tokens
            latency = snapshot.elapsed_seconds
            exhausted_reason = snapshot.exhausted_reason

        else:

            # Mantem compatibilidade com executores sem snapshot
            attempts = state.get("attempts", 0)
            tool_calls = state.get("tool_calls_used", 0)
            input_tokens = None
            output_tokens = None
            latency = elapsed_time
            exhausted_reason = None

        # Recupera os resultados produzidos pelos especialistas
        diagnosis = state.get("diagnosis", "")
        findings = state.get("findings", [])
        patch = state.get("patch", "")
        modified_files = state.get("modified_files", [])
        test_results = state.get("test_results", [])
        last_error = state.get("last_error")

        # Consolida o diagnostico e as evidencias da investigacao
        diagnosis_sections = []

        if diagnosis.strip():
            diagnosis_sections.append(diagnosis.strip())

        if findings:
            findings_text = "\n".join(
                f"- {finding}" for finding in findings
            )

            diagnosis_sections.append(
                f"Evidencias da investigacao:\n{findings_text}"
            )

        # Registra os resultados dos testes publicos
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

        # Registra falhas e ocorrencias da execucao
        if last_error:
            diagnosis_sections.append(
                f"Ocorrencias da execucao:\n{last_error}"
            )

        # Registra o motivo de esgotamento do orcamento
        if exhausted_reason:
            diagnosis_sections.append(
                f"Orcamento esgotado: {exhausted_reason}"
            )

        # Consolida o diagnostico final
        final_diagnosis = (
            "\n\n".join(diagnosis_sections)
            or "A arquitetura multiagente nao produziu um diagnostico"
        )

        # Identifica o esgotamento do orcamento
        budget_exceeded = (
            exhausted_reason is not None
            or latency >= budget.max_seconds
            or tool_calls >= budget.max_tool_calls
            or (
                last_error is not None
                and "orcamento" in last_error.casefold()
            )
        )

        # Verifica se o limite de tentativas foi atingido
        attempts_exhausted = attempts >= budget.max_attempts

        # Determina o status da resolucao
        if budget_exceeded:
            status = "budget_exceeded"

        elif patch.strip() or attempts_exhausted:
            status = "candidate"

        else:
            status = "failed"

        # Registra os indicadores reais da execucao
        metrics = Metrics(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_seconds=latency,
            cost_usd=None,
            tool_calls=tool_calls,
        )

        # Remove arquivos duplicados da lista de modificacoes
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
