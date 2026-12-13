"""Catálogo de bibliotecas Python disponíveis para seleção de issues"""

from collections.abc import Mapping
from types import MappingProxyType

from src.common.schemas import Library


# Biblioteca escolhida para o experimento
REQUESTS_LIBRARY = Library(
    repository="psf/requests",
    python_version="3.12",
    test_command=(
        "python",
        "-m",
        "pytest",
        "-q",
        "tests",
    ),
)


# Catálogo imutável de bibliotecas disponíveis
LIBRARIES: Mapping[str, Library] = MappingProxyType({
    "requests": REQUESTS_LIBRARY,
})


def get_library(name: str) -> Library:
    """Retorna uma biblioteca cadastrada pelo nome"""

    normalized_name = name.strip().lower()

    if not normalized_name:
        raise ValueError("O nome da biblioteca não pode ser vazio")

    try:
        return LIBRARIES[normalized_name]

    except KeyError as exc:
        available = ", ".join(sorted(LIBRARIES))

        raise ValueError(
            f"Biblioteca '{name}' não cadastrada. "
            f"Disponíveis: {available}"
        ) from exc


def list_libraries() -> tuple[Library, ...]:
    """Retorna todas as bibliotecas cadastradas"""

    return tuple(
        LIBRARIES[name]
        for name in sorted(LIBRARIES)
    )