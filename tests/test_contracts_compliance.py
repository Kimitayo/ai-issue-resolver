from __future__ import annotations

import importlib
import inspect
from typing import Protocol, get_type_hints

from src.environments.adapter import (
    SandboxEnvironmentManager,
    SandboxEvaluationTools,
    SandboxWorkspaceTools,
)
from src.environments.manager import EnvironmentManager
from src.tools.mock_tools import MockTools
from src.tools.workspace_tools import WorkspaceTools

EXPECTED_ENV_METHODS = ("setup", "execute", "get_diff", "reset", "cleanup")
EXPECTED_TOOL_METHODS = (
    "read_file",
    "write_file",
    "edit_file",
    "delete_file",
    "list_files",
    "search_code",
    "run_command",
    "get_git_diff",
)


def test_classes_do_not_inherit_protocol() -> None:
    """Garante conformidade por tipagem estrutural sem herdar de typing.Protocol."""
    assert Protocol not in EnvironmentManager.__mro__
    assert Protocol not in WorkspaceTools.__mro__
    assert Protocol not in MockTools.__mro__


def test_required_signatures_exist() -> None:
    for method_name in EXPECTED_ENV_METHODS:
        assert callable(getattr(EnvironmentManager, method_name, None))

    for cls in (WorkspaceTools, MockTools):
        for method_name in EXPECTED_TOOL_METHODS:
            assert callable(getattr(cls, method_name, None))
            assert inspect.signature(getattr(WorkspaceTools, method_name)) == inspect.signature(
                getattr(MockTools, method_name)
            )


def test_alignment_with_repo_contracts_if_present() -> None:
    """Valida compatibilidade dinâmica contra `src/common/contracts.py` sem alterá-lo."""
    try:
        contracts = importlib.import_module("src.common.contracts")
    except ModuleNotFoundError:
        return

    protocol_map = {
        "EnvironmentManager": SandboxEnvironmentManager,
        "WorkspaceTools": SandboxWorkspaceTools,
        "EvaluationTools": SandboxEvaluationTools,
    }

    for contract_name, concrete_cls in protocol_map.items():
        contract_cls = getattr(contracts, contract_name, None)
        if contract_cls is None:
            continue

        assert contract_cls not in concrete_cls.__mro__
        contract_members = {
            name: val
            for name, val in inspect.getmembers(contract_cls, predicate=inspect.isfunction)
            if not name.startswith("_")
        }
        for method_name, contract_fn in contract_members.items():
            assert hasattr(concrete_cls, method_name), (
                f"{concrete_cls.__name__} não implementa '{method_name}' exigido pelo contrato."
            )
            contract_params = list(inspect.signature(contract_fn).parameters.keys())
            impl_params = list(
                inspect.signature(getattr(concrete_cls, method_name)).parameters.keys()
            )
            assert impl_params[: len(contract_params)] == contract_params
            _ = get_type_hints(getattr(concrete_cls, method_name))
