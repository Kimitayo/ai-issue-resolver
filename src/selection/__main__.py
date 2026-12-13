
"""Executa a seleção real de issues e registra suas métricas"""

import argparse
import sys
import time

from pathlib import Path

from dotenv import load_dotenv

from src.common.config import DEFAULT_SEED
from src.common.config import get_llm_identifier
from src.common.llm import create_llm

from src.selection import (
    GitHubClient,
    IssueClassifier,
    Selector,
    get_library,
    save_selection_snapshot,
)

from src.selection.metrics import (
    build_selection_metrics,
    save_selection_metrics,
)

from src.selection.snapshot import DEFAULT_SNAPSHOT_DIR


def main() -> int:
    """Executa a seleção de issues e salva snapshot e métricas"""

    parser = argparse.ArgumentParser(
        description="Seleciona uma issue elegível para o experimento"
    )

    parser.add_argument(
        "--library",
        default="requests",
        help="Biblioteca cadastrada no catálogo",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Seed utilizada na seleção determinística",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Quantidade máxima de issues classificadas pelo Gemini",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_SNAPSHOT_DIR,
        help="Diretório de saída do snapshot e das métricas",
    )

    args = parser.parse_args()

    try:
        # Carrega as variáveis de ambiente
        load_dotenv()

        # Recupera a biblioteca cadastrada
        library = get_library(args.library)

        # Recupera o modelo configurado
        model_name = get_llm_identifier()
        llm = create_llm()

        # Inicializa os componentes
        github_client = GitHubClient()
        classifier = IssueClassifier(llm=llm)

        selector = Selector(
            github_client=github_client,
            classifier=classifier,
            max_issues_to_classify=args.limit,
        )

        print("\n========== SELEÇÃO DE ISSUES ==========")
        print(f"Repositório: {library.repository}")
        print(f"Modelo: {model_name}")
        print(f"Seed: {args.seed}")
        print(f"Limite de classificação: {args.limit}")

        # Executa a seleção e mede sua duração
        start = time.perf_counter()

        result = selector.select(
            library=library,
            seed=args.seed,
        )

        elapsed = time.perf_counter() - start

        # Recupera o uso registrado pelo callback
        input_tokens, output_tokens = classifier.meter.token_usage()

        selected_issue_number = (
            result.case.issue_number
            if result.case is not None
            else None
        )

        # Monta as métricas da execução
        metrics = build_selection_metrics(
            repository=library.repository,
            seed=args.seed,
            selection_status=result.status,
            selected_issue_number=selected_issue_number,
            model=model_name,
            latency_seconds=elapsed,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model_calls=classifier.meter.model_calls,
            selection_message=result.message,
        )

        # Salva as métricas mesmo quando a seleção falha
        metrics_path = save_selection_metrics(
            metrics=metrics,
            output_dir=args.output,
        )

        print("\n========== RESULTADO ==========")
        print(result.model_dump_json(indent=2))

        print("\n========== MÉTRICAS DA SELEÇÃO ==========")
        print(f"Latência: {metrics.latency_seconds:.2f} segundos")
        print(f"Chamadas ao Gemini: {metrics.model_calls}")
        print(f"Tokens de entrada: {metrics.input_tokens}")
        print(f"Tokens de saída: {metrics.output_tokens}")
        print(f"Modelo: {metrics.model}")
        print(f"Situação do custo: {metrics.cost_status}")

        if metrics.cost_usd is not None:
            print(f"Custo estimado: US$ {metrics.cost_usd:.8f}")
        else:
            print("Custo estimado: indisponível")

        if metrics.pricing_error:
            print(f"Erro de configuração de preço: {metrics.pricing_error}")

        print(f"Arquivo de métricas: {metrics_path}")

        if result.status != "selected":
            print("\nNão foi possível concluir a seleção")
            return 2 if result.status == "no_eligible_issue" else 1

        # Persiste o caso selecionado sem alterar snapshots anteriores
        snapshot_path = save_selection_snapshot(
            library=library,
            selection=result,
            output_dir=args.output,
        )

        print("\n========== SNAPSHOT ==========")
        print(f"Arquivo: {snapshot_path}")
        print(f"Issue: #{result.case.issue_number}")
        print(f"Repositório: {result.case.repository}")
        print(f"Commit SHA: {result.case.base_commit}")
        print(f"Seed: {result.case.seed}")

        print("\nSeleção concluída com sucesso")

        return 0

    except Exception as exc:
        print(
            f"\nErro: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
