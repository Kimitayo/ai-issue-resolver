
"""Medição de tokens, chamadas, latência e custo da seleção de issues"""

import math
import os
import re

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from langchain_core.callbacks import UsageMetadataCallbackHandler
from pydantic import BaseModel, ConfigDict, Field


class SelectionLLMMeter:
    """Registra o uso do modelo durante a classificação das issues"""

    def __init__(self):
        self.callback = UsageMetadataCallbackHandler()
        self.model_calls = 0

    def invoke(self, runnable, messages):
        """Executa o modelo com coleta de metadados de uso"""

        self.model_calls += 1

        return runnable.invoke(
            messages,
            config={"callbacks": [self.callback]},
        )

    def token_usage(self) -> tuple[int | None, int | None]:
        """Recupera os totais de tokens registrados pelo callback"""

        usage_records = [
            item
            for item in self.callback.usage_metadata.values()
            if isinstance(item, dict)
        ]

        if not usage_records:
            return None, None

        has_input = any(
            "input_tokens" in item
            for item in usage_records
        )

        has_output = any(
            "output_tokens" in item
            for item in usage_records
        )

        input_tokens = (
            sum(item.get("input_tokens", 0) or 0 for item in usage_records)
            if has_input else None
        )

        output_tokens = (
            sum(item.get("output_tokens", 0) or 0 for item in usage_records)
            if has_output else None
        )

        return input_tokens, output_tokens


class SelectionMetrics(BaseModel):
    """Representa as métricas de uma execução de seleção"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    repository: str
    seed: int
    selection_status: Literal[
        "selected",
        "no_eligible_issue",
        "error",
    ]
    selected_issue_number: int | None = None

    model: str
    latency_seconds: float = Field(ge=0)

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    model_calls: int = Field(ge=0)

    input_price_per_1m_usd: float | None = Field(default=None, ge=0)
    output_price_per_1m_usd: float | None = Field(default=None, ge=0)

    cost_usd: float | None = Field(default=None, ge=0)

    cost_status: Literal[
        "calculated",
        "pricing_not_configured",
        "usage_unavailable",
        "invalid_pricing",
    ]

    pricing_error: str = ""
    selection_message: str = ""
    recorded_at_utc: datetime


def _read_price(
    environment_variable: str,
    fallback_variable: str | None = None,
) -> float | None:
    """Recupera e valida o preço por milhão de tokens."""

    raw_value = os.getenv(environment_variable, "").strip()

    if not raw_value and fallback_variable:
        raw_value = os.getenv(fallback_variable, "").strip()

    if not raw_value:
        return None

    try:
        price = float(raw_value)
    except ValueError as exc:
        raise ValueError(
            f"{environment_variable} precisa conter um número"
        ) from exc

    if not math.isfinite(price) or price < 0:
        raise ValueError(
            f"{environment_variable} precisa ser finito e não negativo"
        )

    return price


def build_selection_metrics(
    repository: str,
    seed: int,
    selection_status: str,
    selected_issue_number: int | None,
    model: str,
    latency_seconds: float,
    input_tokens: int | None,
    output_tokens: int | None,
    model_calls: int,
    selection_message: str = "",
) -> SelectionMetrics:
    """Calcula as métricas e estima o custo quando há dados suficientes"""

    pricing_error = ""

    provider = model.split("::", 1)[0] if "::" in model else (
        os.getenv("LLM_PROVIDER", "google").strip().lower()
    )

    legacy_input = (
        "GEMINI_INPUT_PRICE_PER_1M_USD"
        if provider in {"google", "gemini"}
        else None
    )

    legacy_output = (
        "GEMINI_OUTPUT_PRICE_PER_1M_USD"
        if provider in {"google", "gemini"}
        else None
    )

    try:
        input_price = _read_price(
            "LLM_INPUT_PRICE_PER_1M_USD",
            legacy_input,
        )

        output_price = _read_price(
            "LLM_OUTPUT_PRICE_PER_1M_USD",
            legacy_output,
        )

    except ValueError as exc:
        input_price = None
        output_price = None
        pricing_error = str(exc)



    cost_usd = None

    if pricing_error:
        cost_status = "invalid_pricing"

    elif input_tokens is None or output_tokens is None:
        cost_status = "usage_unavailable"

    elif input_price is None or output_price is None:
        cost_status = "pricing_not_configured"

    else:
        cost_usd = (
            input_tokens * input_price
            + output_tokens * output_price
        ) / 1_000_000

        cost_status = "calculated"

    return SelectionMetrics(
        repository=repository,
        seed=seed,
        selection_status=selection_status,
        selected_issue_number=selected_issue_number,
        model=model,
        latency_seconds=latency_seconds,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_calls=model_calls,
        input_price_per_1m_usd=input_price,
        output_price_per_1m_usd=output_price,
        cost_usd=cost_usd,
        cost_status=cost_status,
        pricing_error=pricing_error,
        selection_message=selection_message,
        recorded_at_utc=datetime.now(timezone.utc),
    )


def save_selection_metrics(
    metrics: SelectionMetrics,
    output_dir: str | Path,
) -> Path:
    """Salva as métricas em um JSON separado do snapshot congelado"""

    directory = Path(output_dir) / "metrics"
    directory.mkdir(parents=True, exist_ok=True)

    repository_slug = re.sub(
        r"[^A-Za-z0-9_-]+",
        "-",
        metrics.repository.replace("/", "-"),
    ).strip("-_")

    timestamp = metrics.recorded_at_utc.strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    filename = (
        f"{repository_slug}"
        f"-seed-{metrics.seed}"
        f"-{timestamp}.json"
    )

    destination = directory / filename

    destination.write_text(
        metrics.model_dump_json(indent=2),
        encoding="utf-8",
    )

    return destination
