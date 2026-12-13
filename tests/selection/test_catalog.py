"""Testes do catálogo de bibliotecas"""

import operator

import pytest

from src.common.schemas import Library
from src.selection.catalog import (
    LIBRARIES,
    REQUESTS_LIBRARY,
    get_library,
    list_libraries,
)


def test_requests_library_configuration():
    """Verifica a configuração da biblioteca Requests"""

    library = get_library("requests")

    assert isinstance(library, Library)
    assert library.repository == "psf/requests"
    assert library.python_version == "3.12"

    assert library.test_command == (
        "python",
        "-m",
        "pytest",
        "-q",
        "tests",
    )


def test_get_library_normalizes_name():
    """Verifica se a busca ignora espaços e letras maiúsculas"""

    assert get_library(" REQUESTS ") == REQUESTS_LIBRARY


def test_list_libraries():
    """Verifica se o catálogo retorna as bibliotecas cadastradas"""

    libraries = list_libraries()

    assert len(libraries) == 1
    assert libraries[0] == REQUESTS_LIBRARY


def test_unknown_library():
    """Verifica se bibliotecas desconhecidas geram erro"""

    with pytest.raises(ValueError, match="não cadastrada"):
        get_library("biblioteca-inexistente")


def test_catalog_is_immutable():
    """Verifica se o catálogo impede alterações"""

    with pytest.raises(TypeError):
        operator.setitem(
            LIBRARIES,
            "outra-biblioteca",
            REQUESTS_LIBRARY,
        )