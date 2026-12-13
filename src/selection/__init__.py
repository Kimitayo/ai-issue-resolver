
"""Interface pública do módulo de seleção de issues"""

from src.selection.catalog import (
    LIBRARIES,
    REQUESTS_LIBRARY,
    get_library,
    list_libraries,
)

from src.selection.github_client import (
    GitHubAPIError,
    GitHubClient,
)

from src.selection.classifier import (
    IssueClassifier,
    IssueClassifierError,
)


__all__ = [
    "LIBRARIES",
    "REQUESTS_LIBRARY",
    "get_library",
    "list_libraries",
    "GitHubAPIError",
    "GitHubClient",
    "IssueClassifier",
    "IssueClassifierError",
]
