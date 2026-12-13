
"""Testes das métricas de seleção, cálculo de custo e persistência"""

import json

import pytest

from src.selection.metrics import (
    SelectionLLMMeter,
    build_selection_metrics,
    save_selection_metrics,
)

from datetime import datetime, timezone

from src.selection.metrics import SelectionMetrics

from datetime import datetime, timezone

from src.selection.metrics import SelectionMetrics


def test_meter_counts_model_calls():
    """Verifica contagem de chamadas ao modelo"""

    class FakeRunnable:
        def invoke(self, messages, config=None):
            self.config = config
            return "resposta"

    runnable = FakeRunnable()
    meter = SelectionLLMMeter()

    result = meter.invoke(runnable, [])

    assert result == "resposta"
    assert meter.model_calls == 1
    assert runnable.config is not None


def test_meter_returns_none_without_usage_metadata():
    """Verifica que ausência de metadados não vira zero artificial"""

    meter = SelectionLLMMeter()

    input_tokens, output_tokens = meter.token_usage()

    assert input_tokens is None
    assert output_tokens is None


def test_calculates_cost_with_configured_prices(monkeypatch):
    """Verifica cálculo do custo com preços configurados"""

    monkeypatch.setenv(
        "GEMINI_INPUT_PRICE_PER_1M_USD",
        "0.10",
    )

    monkeypatch.setenv(
        "GEMINI_OUTPUT_PRICE_PER_1M_USD",
        "0.20",
    )

    metrics = build_selection_metrics(
        repository="psf/requests",
        seed=42,
        selection_status="selected",
        selected_issue_number=7651,
        model="modelo-de-teste",
        latency_seconds=10.5,
        input_tokens=1000,
        output_tokens=500,
        model_calls=2,
    )

    assert metrics.cost_status == "calculated"
    assert metrics.cost_usd == pytest.approx(0.0002)


def test_cost_is_null_without_pricing(monkeypatch):
    """Verifica ausência de custo quando não existem preços configurados"""

    monkeypatch.delenv(
        "GEMINI_INPUT_PRICE_PER_1M_USD",
        raising=False,
    )

    monkeypatch.delenv(
        "GEMINI_OUTPUT_PRICE_PER_1M_USD",
        raising=False,
    )

    metrics = build_selection_metrics(
        repository="psf/requests",
        seed=42,
        selection_status="selected",
        selected_issue_number=7651,
        model="modelo-de-teste",
        latency_seconds=10.5,
        input_tokens=1000,
        output_tokens=500,
        model_calls=2,
    )

    assert metrics.cost_usd is None
    assert metrics.cost_status == "pricing_not_configured"


def test_cost_is_null_without_usage(monkeypatch):
    """Verifica ausência de custo quando os tokens não estão disponíveis"""

    monkeypatch.setenv(
        "GEMINI_INPUT_PRICE_PER_1M_USD",
        "0.10",
    )

    monkeypatch.setenv(
        "GEMINI_OUTPUT_PRICE_PER_1M_USD",
        "0.20",
    )

    metrics = build_selection_metrics(
        repository="psf/requests",
        seed=42,
        selection_status="selected",
        selected_issue_number=7651,
        model="modelo-de-teste",
        latency_seconds=10.5,
        input_tokens=None,
        output_tokens=None,
        model_calls=2,
    )

    assert metrics.cost_usd is None
    assert metrics.cost_status == "usage_unavailable"


def test_invalid_price_does_not_break_metrics(monkeypatch):
    """Verifica tratamento de preços inválidos sem perder a execução"""

    monkeypatch.setenv(
        "GEMINI_INPUT_PRICE_PER_1M_USD",
        "preco-invalido",
    )

    monkeypatch.setenv(
        "GEMINI_OUTPUT_PRICE_PER_1M_USD",
        "0.20",
    )

    metrics = build_selection_metrics(
        repository="psf/requests",
        seed=42,
        selection_status="selected",
        selected_issue_number=7651,
        model="modelo-de-teste",
        latency_seconds=10.5,
        input_tokens=1000,
        output_tokens=500,
        model_calls=2,
    )

    assert metrics.cost_usd is None
    assert metrics.cost_status == "invalid_pricing"
    assert metrics.pricing_error


def test_saves_metrics_to_json(tmp_path):
    """Verifica persistência das métricas em JSON"""

    metrics = build_selection_metrics(
        repository="psf/requests",
        seed=42,
        selection_status="selected",
        selected_issue_number=7651,
        model="modelo-de-teste",
        latency_seconds=10.5,
        input_tokens=1000,
        output_tokens=500,
        model_calls=2,
    )

    path = save_selection_metrics(
        metrics,
        tmp_path,
    )

    assert path.exists()
    assert path.suffix == ".json"
    assert path.parent.name == "metrics"

    saved = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert saved["repository"] == "psf/requests"
    assert saved["selected_issue_number"] == 7651
    assert saved["seed"] == 42
    assert saved["model_calls"] == 2





