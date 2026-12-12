
"""
Testes unitários do controlador global de orçamento.

Verifica:
- Inicialização dos contadores.
- Limite de chamadas de ferramentas.
- Contabilização de tentativas.
- Limite de tokens.
- Limite de tempo.
- Bloqueio de novas ações.
- Registro de métricas.
"""

import pytest

from src.common.schemas import Budget

from src.architectures.multi_agent.budget import (
    BudgetController,
    BudgetExceededError,
    AttemptLimitExceededError,
)


class FakeClock:
    """Relógio controlável para testes de tempo."""

    def __init__(self):
        self.current_time = 100.0

    def __call__(self):
        return self.current_time

    def advance(self, seconds):
        self.current_time += seconds


def test_initial_budget():

    controller = BudgetController(Budget())

    snapshot = controller.snapshot()

    assert snapshot.attempts == 0
    assert snapshot.tool_calls == 0
    assert snapshot.input_tokens is None
    assert snapshot.output_tokens is None
    assert snapshot.total_tokens is None
    assert snapshot.exhausted_reason is None


def test_tool_calls_are_counted():

    controller = BudgetController(
        Budget(max_tool_calls=3)
    )

    assert controller.record_tool_call() == 1
    assert controller.record_tool_call() == 2
    assert controller.record_tool_call() == 3

    snapshot = controller.snapshot()

    assert snapshot.tool_calls == 3
    assert snapshot.exhausted_reason == "max_tool_calls"
    assert controller.is_exhausted


def test_tool_calls_cannot_exceed_limit():

    controller = BudgetController(
        Budget(max_tool_calls=2)
    )

    controller.record_tool_call()
    controller.record_tool_call()

    with pytest.raises(BudgetExceededError):
        controller.record_tool_call()


def test_attempts_are_counted():

    controller = BudgetController(
        Budget(max_attempts=3)
    )

    assert controller.record_attempt() == 1
    assert controller.record_attempt() == 2
    assert controller.record_attempt() == 3

    assert controller.attempts_exhausted


def test_attempt_limit_does_not_exhaust_global_budget():

    controller = BudgetController(
        Budget(max_attempts=1)
    )

    controller.record_attempt()

    with pytest.raises(AttemptLimitExceededError):
        controller.record_attempt()

    assert not controller.is_exhausted


def test_llm_usage_is_accumulated():

    controller = BudgetController(Budget())

    controller.record_llm_usage(
        input_tokens=100,
        output_tokens=50,
    )

    controller.record_llm_usage(
        input_tokens=200,
        output_tokens=100,
    )

    snapshot = controller.snapshot()

    assert snapshot.input_tokens == 300
    assert snapshot.output_tokens == 150
    assert snapshot.total_tokens == 450


def test_token_limit_exhausts_budget():

    controller = BudgetController(
        Budget(max_tokens=100)
    )

    controller.record_llm_usage(
        input_tokens=60,
        output_tokens=40,
    )

    assert controller.is_exhausted

    with pytest.raises(BudgetExceededError):
        controller.ensure_can_start_action()


def test_time_limit_exhausts_budget():

    clock = FakeClock()

    controller = BudgetController(
        Budget(max_seconds=10),
        clock=clock,
    )

    clock.advance(11)

    assert controller.is_exhausted

    with pytest.raises(BudgetExceededError):
        controller.ensure_can_start_action()


def test_remaining_seconds():

    clock = FakeClock()

    controller = BudgetController(
        Budget(max_seconds=100),
        clock=clock,
    )

    clock.advance(30)

    assert controller.remaining_seconds == 70


def test_snapshot_registers_all_metrics():

    clock = FakeClock()

    controller = BudgetController(
        Budget(),
        clock=clock,
    )

    controller.record_attempt()
    controller.record_tool_call()

    controller.record_llm_usage(
        input_tokens=500,
        output_tokens=200,
    )

    clock.advance(5)

    snapshot = controller.snapshot()

    assert snapshot.attempts == 1
    assert snapshot.tool_calls == 1
    assert snapshot.total_tokens == 700
    assert snapshot.elapsed_seconds == 5


def test_unknown_token_usage_is_not_zero():

    controller = BudgetController(Budget())

    controller.record_llm_usage(
        input_tokens=None,
        output_tokens=None,
    )

    snapshot = controller.snapshot()

    assert snapshot.total_tokens is None


def test_negative_token_usage_is_rejected():

    controller = BudgetController(Budget())

    with pytest.raises(ValueError):
        controller.record_llm_usage(
            input_tokens=-10,
            output_tokens=20,
        )


def test_tool_reservation_preserves_git_diff_call():

    controller = BudgetController(
        Budget(max_tool_calls=3)
    )

    controller.record_tool_call(reserve=1)
    controller.record_tool_call(reserve=1)

    with pytest.raises(BudgetExceededError):
        controller.record_tool_call(reserve=1)

    assert controller.snapshot().tool_calls == 2

    # Utiliza a chamada que estava reservada para o diff
    assert controller.record_tool_call() == 3


def test_llm_can_finish_after_tool_limit():

    controller = BudgetController(
        Budget(max_tool_calls=1)
    )

    controller.record_tool_call()

    # O limite de ferramentas não impede uma chamada ao LLM
    controller.ensure_can_start_llm()

    # Novas ferramentas continuam bloqueadas
    with pytest.raises(BudgetExceededError):
        controller.ensure_can_start_action()


def test_llm_respects_time_limit():

    clock = FakeClock()

    controller = BudgetController(
        Budget(max_seconds=10),
        clock=clock,
    )

    clock.advance(10)

    with pytest.raises(BudgetExceededError):
        controller.ensure_can_start_llm()
