
"""Testes da interface pública do módulo de seleção"""

from src.selection import Selector, IssueSelector


def test_selector_matches_integration_contract():
    """Verifica a interface oficial definida pelo projeto"""

    assert Selector is IssueSelector
    assert callable(Selector.select)


def test_selector_is_publicly_importable():
    """Verifica se a classe pode ser importada pelo pacote"""

    selector = Selector(
        github_client=object(),
        classifier=object(),
    )

    assert isinstance(selector, IssueSelector)
