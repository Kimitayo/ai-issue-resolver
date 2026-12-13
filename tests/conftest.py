from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.environments.backends import is_docker_available
from src.environments.manager import EnvironmentManager
from src.environments.models import DEFAULT_SANDBOX_IMAGE, DockerConfig
from src.security.guard import SandboxSecurity
from src.security.policy import SecurityPolicy
from src.tools.mock_tools import MockTools
from src.tools.workspace_tools import WorkspaceTools


@pytest.fixture
def sample_git_repo(tmp_path: Path) -> Path:
    """Cria um repositório Git real com código e teste para validação efetiva no sandbox."""
    repo = tmp_path / "upstream_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    (repo / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npythonpath = ["."]\n',
        encoding="utf-8",
    )
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "src" / "calculator.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a - b  # bug intencional\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_calculator.py").write_text(
        "from src.calculator import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    (repo / ".env").write_text("GITHUB_TOKEN=ghp_supersecret123456789012345678\n", encoding="utf-8")

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True)
    subprocess.run(["git", "add", "pyproject.toml", "src", "tests"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=repo, check=True, capture_output=True)
    return repo


@pytest.fixture
def security_guard(tmp_path: Path) -> SandboxSecurity:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    return SandboxSecurity(SecurityPolicy(workspace_root=workspace))


@pytest.fixture
def env_manager(sample_git_repo: Path, tmp_path: Path) -> Iterator[EnvironmentManager]:
    manager = EnvironmentManager(base_temp_dir=tmp_path / "sandboxes")
    manager.setup(sample_git_repo)
    try:
        yield manager
    finally:
        manager.cleanup()


@pytest.fixture
def docker_env_manager(sample_git_repo: Path, tmp_path: Path) -> Iterator[EnvironmentManager]:
    """Fixture para testes de integração reais com daemon Docker ativo."""
    if not is_docker_available():
        pytest.skip("Daemon Docker indisponível neste ambiente.")

    manager = EnvironmentManager(
        base_temp_dir=tmp_path / "docker_sandboxes",
        backend="docker",
        docker_config=DockerConfig(image=DEFAULT_SANDBOX_IMAGE),
    )
    manager.setup(sample_git_repo)
    try:
        yield manager
    finally:
        manager.cleanup()


@pytest.fixture
def workspace_tools(env_manager: EnvironmentManager) -> WorkspaceTools:
    return WorkspaceTools.from_environment(env_manager)


@pytest.fixture
def mock_tools() -> MockTools:
    """Fixture exclusiva para desenvolvimento rápido sem execução real."""
    return MockTools(
        initial_files={
            "src/app.py": "def greet(name: str) -> str:\n    return f'Hello, {name}'\n",
            "README.md": "# Sample Project\n",
        }
    )
