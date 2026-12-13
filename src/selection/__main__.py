
"""Ponto de entrada para executar a seleção real de issues"""

import argparse
import sys
import time

from pathlib import Path

from dotenv import load_dotenv

from src.common.config import DEFAULT_SEED
from src.common.llm import create_llm

from src.selection import (
    GitHubClient,
    IssueClassifier,
    Selector,
    get_library,
    save_selection_snapshot,
)

from src.selection.snapshot import DEFAULT_SNAPSHOT_DIR


def main() -> int:
    """Executa a seleção de issues e salva o snapshot"""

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
        help="Diretório de saída do snapshot",
    )

    args = parser.parse_args()

    try:
        # Carrega as variáveis de ambiente
        load_dotenv()

        # Recupera a biblioteca cadastrada
        library = get_library(args.library)

        # Inicializa o modelo Gemini
        llm = create_llm()

        # Inicializa os componentes de seleção
        github_client = GitHubClient()
        classifier = IssueClassifier(llm=llm)

        selector = Selector(
            github_client=github_client,
            classifier=classifier,
            max_issues_to_classify=args.limit,
        )

        print("\n========== SELEÇÃO DE ISSUES ==========")
        print(f"Repositório: {library.repository}")
        print(f"Seed: {args.seed}")
        print(f"Limite de classificação: {args.limit}")

        # Executa a seleção e mede sua duração
        start = time.perf_counter()

        result = selector.select(
            library=library,
            seed=args.seed,
        )

        elapsed = time.perf_counter() - start

        print("\n========== RESULTADO ==========")
        print(result.model_dump_json(indent=2))
        print(f"\nTempo de seleção: {elapsed:.2f} segundos")

        if result.status != "selected":
            print("\nNão foi possível concluir a seleção")
            return 2 if result.status == "no_eligible_issue" else 1

        # Persiste o caso selecionado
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
