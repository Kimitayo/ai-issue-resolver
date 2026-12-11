
"""
Controlador global de orçamento da arquitetura multiagente.

Responsabilidades:
- Controlar o número global de tentativas de implementação.
- Contabilizar chamadas de ferramentas, inclusive as que falham.
- Contabilizar tokens de entrada e saída dos modelos.
- Controlar o tempo total da execução.
- Impedir o início de novas ações quando o orçamento acabar.
- Disponibilizar um resumo do consumo para o Resolver.

O mesmo controlador deverá ser compartilhado pelo Supervisor
e pelos três agentes especialistas.
"""

from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Callable

from src.common.schemas import Budget


class BudgetExceededError(RuntimeError):
    """Indica que o orçamento global da execução foi esgotado."""

    def __init__(self, reason: str):
        self.reason = reason

        messages = {
            "max_seconds": "Orçamento de tempo esgotado",
            "max_tool_calls": "Orçamento de chamadas de ferramentas esgotado",
            "max_tokens": "Orçamento de tokens esgotado",
        }

        super().__init__(messages.get(reason, reason))


class AttemptLimitExceededError(RuntimeError):
    """Indica que o limite de tentativas de implementação foi atingido."""


@dataclass(frozen=True)
class BudgetSnapshot:
    """Representa uma fotografia do consumo do orçamento."""

    attempts: int
    tool_calls: int
    input_tokens: int | None
    output_tokens: int | None
    elapsed_seconds: float
    exhausted_reason: str | None

    @property
    def total_tokens(self) -> int | None:
        if self.input_tokens is None and self.output_tokens is None:
            return None

        return (self.input_tokens or 0) + (self.output_tokens or 0)


class BudgetController:
    """
    Controla os limites de uma execução multiagente.

    Deve existir apenas uma instância compartilhada por execução.
    """

    def __init__(
        self,
        budget: Budget,
        clock: Callable[[], float] = monotonic,
    ):
        self.budget = budget
        self._clock = clock

        self._started_at = clock()

        self._attempts = 0
        self._tool_calls = 0

        self._input_tokens: int | None = None
        self._output_tokens: int | None = None

        self._exhausted_reason: str | None = None

        # Protege os contadores contra atualizações simultâneas.
        self._lock = RLock()


    def ensure_can_start_llm(self) -> None:
        """Verifica se uma chamada ao modelo pode começar"""

        with self._lock:

            # Verifica o limite de tempo
            if self._elapsed_seconds() >= self.budget.max_seconds:
                self._exhausted_reason = "max_seconds"
                raise BudgetExceededError("max_seconds")

            # Verifica o limite de tokens quando existe uso conhecido
            total_tokens = self._total_tokens()

            if (
                total_tokens is not None
                and total_tokens >= self.budget.max_tokens
            ):
                self._exhausted_reason = "max_tokens"
                raise BudgetExceededError("max_tokens")


    def _elapsed_seconds(self) -> float:
        return max(0.0, self._clock() - self._started_at)

    def _total_tokens(self) -> int | None:
        if self._input_tokens is None and self._output_tokens is None:
            return None

        return (
            (self._input_tokens or 0)
            + (self._output_tokens or 0)
        )

    def _refresh_limits(self) -> None:
        """Atualiza o estado dos limites globais."""

        if self._exhausted_reason is not None:
            return

        if self._elapsed_seconds() >= self.budget.max_seconds:
            self._exhausted_reason = "max_seconds"
            return

        total_tokens = self._total_tokens()

        if (
            total_tokens is not None
            and total_tokens >= self.budget.max_tokens
        ):
            self._exhausted_reason = "max_tokens"
            return

        if self._tool_calls >= self.budget.max_tool_calls:
            self._exhausted_reason = "max_tool_calls"

    def _raise_if_exhausted(self) -> None:
        self._refresh_limits()

        if self._exhausted_reason is not None:
            raise BudgetExceededError(self._exhausted_reason)

    def ensure_can_start_action(self) -> None:
        """Verifica se uma nova ação pode ser iniciada."""

        with self._lock:
            self._raise_if_exhausted()


    def record_tool_call(self, reserve: int = 0) -> int:
        """
        Reserva uma chamada de ferramenta antes da execução

        Permite preservar chamadas para operações prioritárias
        """

        # Valida a quantidade reservada
        if reserve < 0 or reserve >= self.budget.max_tool_calls:
            raise ValueError("Reserva de chamadas inválida")

        with self._lock:

            # Verifica se algum limite global já foi esgotado
            self._raise_if_exhausted()

            # Calcula quantas chamadas podem ser utilizadas
            available_limit = self.budget.max_tool_calls - reserve

            # Impede consumir chamadas reservadas
            if self._tool_calls >= available_limit:
                raise BudgetExceededError("max_tool_calls")

            # Registra a chamada antes de executar a ferramenta
            self._tool_calls += 1

            # Identifica o esgotamento do limite
            if self._tool_calls >= self.budget.max_tool_calls:
                self._exhausted_reason = "max_tool_calls"

            return self._tool_calls



    def record_attempt(self) -> int:
        """
        Registra uma tentativa de implementação já iniciada
        """

        with self._lock:

            if self._attempts >= self.budget.max_attempts:
                raise AttemptLimitExceededError(
                    "Limite de tentativas de implementação atingido"
                )

            self._attempts += 1

            return self._attempts


    def record_llm_usage(
        self,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> None:
        """Registra o consumo real informado pelo provedor."""

        for value in (input_tokens, output_tokens):
            if value is not None and (
                not isinstance(value, int) or value < 0
            ):
                raise ValueError("Quantidade de tokens inválida")

        with self._lock:
            if input_tokens is not None:
                self._input_tokens = (
                    (self._input_tokens or 0) + input_tokens
                )

            if output_tokens is not None:
                self._output_tokens = (
                    (self._output_tokens or 0) + output_tokens
                )

            self._refresh_limits()


    def record_remote_usage(
        self,
        tool_calls: int,
        input_tokens: int | None,
        output_tokens: int | None,
        exhausted_reason: str | None = None,
    ) -> None:
        """Registra o consumo informado por um agente remoto"""

        # Valida a quantidade de chamadas recebidas
        if (
            not isinstance(tool_calls, int)
            or isinstance(tool_calls, bool)
            or tool_calls < 0
        ):
            raise ValueError("Quantidade de chamadas inválida")

        # Valida os tokens recebidos
        for value in (input_tokens, output_tokens):
            if value is not None and (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 0
            ):
                raise ValueError("Quantidade de tokens inválida")

        # Valida o motivo de esgotamento informado
        valid_reasons = {
            "max_seconds",
            "max_tool_calls",
            "max_tokens",
        }

        if (
            exhausted_reason is not None
            and exhausted_reason not in valid_reasons
        ):
            raise ValueError("Motivo de esgotamento inválido")

        with self._lock:

            # Registra as chamadas que já aconteceram no servidor remoto
            self._tool_calls += tool_calls

            # Atualiza os tokens de entrada
            if input_tokens is not None:
                self._input_tokens = (
                    (self._input_tokens or 0) + input_tokens
                )

            # Atualiza os tokens de saída
            if output_tokens is not None:
                self._output_tokens = (
                    (self._output_tokens or 0) + output_tokens
                )

            # Preserva o motivo de esgotamento informado pelo especialista
            if (
                self._exhausted_reason is None
                and exhausted_reason is not None
            ):
                self._exhausted_reason = exhausted_reason

            # Reavalia os limites globais
            self._refresh_limits()


    @property
    def is_exhausted(self) -> bool:
        """Indica se algum limite global foi esgotado."""

        with self._lock:
            self._refresh_limits()
            return self._exhausted_reason is not None

    @property
    def attempts_exhausted(self) -> bool:
        """Indica se não existem novas tentativas disponíveis."""

        with self._lock:
            return self._attempts >= self.budget.max_attempts

    @property
    def remaining_seconds(self) -> float:
        """Retorna o tempo restante."""

        with self._lock:
            self._refresh_limits()

            return max(
                0.0,
                self.budget.max_seconds - self._elapsed_seconds(),
            )

    def snapshot(self) -> BudgetSnapshot:
        """Retorna os indicadores atuais da execução."""

        with self._lock:
            self._refresh_limits()

            return BudgetSnapshot(
                attempts=self._attempts,
                tool_calls=self._tool_calls,
                input_tokens=self._input_tokens,
                output_tokens=self._output_tokens,
                elapsed_seconds=self._elapsed_seconds(),
                exhausted_reason=self._exhausted_reason,
            )
