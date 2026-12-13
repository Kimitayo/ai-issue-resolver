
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

from src.selection.policy import (
    IssueAssessment,
    assess_eligibility,
    precheck_issue,
)

from src.selection.selector import IssueSelector

from src.selection.snapshot import (
    SelectionSnapshot,
    save_selection_snapshot,
    load_selection_snapshot,
)

from src.selection.service import (
    DiscoverySession,
    IssueSelectionService,
    SelectionCompletion,
)

# Mantém compatibilidade com o contrato de integração
Selector = IssueSelector


__all__ = [
    "LIBRARIES",
    "REQUESTS_LIBRARY",
    "get_library",
    "list_libraries",
    "GitHubAPIError",
    "GitHubClient",
    "IssueClassifier",
    "IssueClassifierError",
    "IssueAssessment",
    "assess_eligibility",
    "precheck_issue",
    "IssueSelector",
    "Selector",
    "SelectionSnapshot",
    "save_selection_snapshot",
    "load_selection_snapshot",
    "DiscoverySession",
    "IssueSelectionService",
    "SelectionCompletion",
]
