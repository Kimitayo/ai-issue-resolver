"""Interface pública do módulo de seleção de issues"""

from src.selection.catalog import (
    LIBRARIES,
    REQUESTS_LIBRARY,
    get_library,
    list_libraries,
)

__all__ = [
    "LIBRARIES",
    "REQUESTS_LIBRARY",
    "get_library",
    "list_libraries",
]