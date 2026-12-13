from __future__ import annotations

import pytest

from src.security.exceptions import PathTraversalError
from src.tools.mock_tools import MockTools
from src.tools.workspace_tools import WorkspaceTools


def test_real_workflow_read_search_edit_and_verify(workspace_tools: WorkspaceTools) -> None:
    assert workspace_tools.is_mock is False

    files = workspace_tools.list_files()
    assert "src/calculator.py" in files
    assert "tests/test_calculator.py" in files

    matches = workspace_tools.search_code("return a - b", path="src")
    assert len(matches) == 1
    assert matches[0]["file"] == "src/calculator.py"
    assert matches[0]["line"] == 2

    workspace_tools.edit_file(
        path="src/calculator.py",
        old_text="return a - b  # bug intencional",
        new_text="return a + b",
    )

    test_run = workspace_tools.run_command(["pytest", "-q"])
    assert test_run.succeeded, f"stdout: {test_run.stdout}\nstderr: {test_run.stderr}"
    assert "+    return a + b" in workspace_tools.get_git_diff()


def test_workspace_tools_blocks_escaping_sandbox(workspace_tools: WorkspaceTools) -> None:
    with pytest.raises(PathTraversalError):
        workspace_tools.read_file("../../etc/passwd")


def test_mock_tools_is_explicitly_marked_and_isolated(mock_tools: MockTools) -> None:
    assert mock_tools.is_mock is True
    assert "Hello" in mock_tools.read_file("src/app.py")
    mock_tools.edit_file("src/app.py", "Hello", "Hi")
    assert "Hi" in mock_tools.read_file("src/app.py")
    assert len(mock_tools.call_log) == 3
