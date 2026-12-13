from __future__ import annotations

from pathlib import Path

from src.environments.manager import EnvironmentManager


def test_sandbox_isolates_mutations_from_upstream_repo(
    env_manager: EnvironmentManager,
    sample_git_repo: Path,
) -> None:
    sandbox_file = env_manager.workspace_path / "src" / "calculator.py"
    sandbox_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

    assert "return a - b" in (sample_git_repo / "src" / "calculator.py").read_text(encoding="utf-8")
    assert "-    return a - b" in env_manager.get_diff()


def test_real_command_execution_and_reset(env_manager: EnvironmentManager) -> None:
    failing = env_manager.execute(["pytest", "-q"])
    assert not failing.succeeded, f"stderr: {failing.stderr}"
    assert failing.exit_code == 1, f"stdout: {failing.stdout}\nstderr: {failing.stderr}"

    (env_manager.workspace_path / "src" / "calculator.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )
    passing = env_manager.execute(["pytest", "-q"])
    assert passing.succeeded, f"stdout: {passing.stdout}\nstderr: {passing.stderr}"

    env_manager.reset()
    assert env_manager.get_diff() == ""


def test_command_timeout_is_enforced(env_manager: EnvironmentManager) -> None:
    result = env_manager.execute(["python", "-c", "import time; time.sleep(3)"], timeout=1)
    assert result.timed_out is True
    assert not result.succeeded
