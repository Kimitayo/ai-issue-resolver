from __future__ import annotations

from pathlib import Path

import pytest

from src.environments.backends import (
    DockerSandboxBackend,
    is_docker_available,
    resolve_docker_dockerfile,
)
from src.environments.manager import EnvironmentManager
from src.environments.models import (
    DEFAULT_SANDBOX_IMAGE,
    FALLBACK_SANDBOX_IMAGE,
    DockerConfig,
)
from src.security.exceptions import CommandNotAllowedError, PathTraversalError
from src.security.guard import SandboxSecurity
from src.security.policy import SecurityPolicy
from src.tools.workspace_tools import WorkspaceTools


def test_docker_directory_assets_exist_and_are_hardened() -> None:
    dockerfile = resolve_docker_dockerfile()
    docker_dir = dockerfile.parent

    assert (docker_dir / "entrypoint.sh").is_file()
    assert (docker_dir / ".dockerignore").is_file()
    assert (docker_dir / "docker-compose.yml").is_file()

    content = dockerfile.read_text(encoding="utf-8")
    assert "git" in content
    assert "pytest" in content
    assert "safe.directory /workspace" in content
    assert "USER sandbox" in content


def test_docker_backend_builds_hardened_run_and_exec_commands(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    security = SandboxSecurity(SecurityPolicy(workspace_root=workspace, allow_network=False))
    backend = DockerSandboxBackend(
        workspace=workspace,
        security=security,
        sandbox_id="sbx_test123",
        config=DockerConfig(
            image=DEFAULT_SANDBOX_IMAGE,
            memory_limit="256m",
            cpu_limit=0.5,
        ),
    )

    run_cmd = backend.build_run_command(image=DEFAULT_SANDBOX_IMAGE)
    assert "--network" in run_cmd and "none" in run_cmd
    assert "--cap-drop" in run_cmd and "ALL" in run_cmd
    assert "no-new-privileges" in run_cmd
    assert f"{workspace}:/workspace:rw" in run_cmd
    assert "HOME=/tmp" in run_cmd

    backend._container_id = "deadbeef1234"
    clean_env = security.build_sanitized_env(
        {"PATH": "/usr/local/bin", "GITHUB_TOKEN": "ghp_123456789012345678901234", "APP_ENV": "test"}
    )
    exec_cmd = backend.build_exec_command(["pytest", "-q"], rel_cwd="tests", env=clean_env)

    assert exec_cmd[:4] == ["docker", "exec", "--workdir", "/workspace/tests"]
    assert "APP_ENV=test" in exec_cmd
    assert not any(arg.startswith("PATH=") for arg in exec_cmd)
    assert not any(arg.startswith("GITHUB_TOKEN=") for arg in exec_cmd)


def test_docker_image_resolution_supports_fallback_and_autobuild(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    security = SandboxSecurity(SecurityPolicy(workspace_root=workspace))

    monkeypatch.setattr("src.environments.backends.docker_image_exists", lambda _: False)

    # Sem auto_build e sem imagem local construída, usa fallback_image
    backend_fallback = DockerSandboxBackend(
        workspace=workspace,
        security=security,
        sandbox_id="sbx_fb",
        config=DockerConfig(auto_build=False),
    )
    assert backend_fallback.resolve_runtime_image() == FALLBACK_SANDBOX_IMAGE

    # Com auto_build=True, constrói a partir de docker/Dockerfile
    built: list[str] = []
    monkeypatch.setattr(
        "src.environments.backends.build_sandbox_image",
        lambda image, dockerfile=None: built.append(image),
    )
    backend_autobuild = DockerSandboxBackend(
        workspace=workspace,
        security=security,
        sandbox_id="sbx_ab",
        config=DockerConfig(auto_build=True),
    )
    assert backend_autobuild.resolve_runtime_image() == DEFAULT_SANDBOX_IMAGE
    assert built == [DEFAULT_SANDBOX_IMAGE]


def test_docker_setup_fails_cleanly_without_docker_binary(
    sample_git_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.environments.backends.shutil.which", lambda _: None)
    manager = EnvironmentManager(base_temp_dir=tmp_path / "sbx", backend="docker")

    with pytest.raises(RuntimeError, match="docker"):
        manager.setup(sample_git_repo)


@pytest.mark.skipif(not is_docker_available(), reason="Daemon Docker indisponível.")
def test_real_docker_execution_and_workspace_tools_integration(
    docker_env_manager: EnvironmentManager,
    sample_git_repo: Path,
) -> None:
    assert docker_env_manager.info is not None
    assert docker_env_manager.info.backend == "docker"
    assert docker_env_manager.info.container_id

    tools = WorkspaceTools.from_environment(docker_env_manager)
    tools.edit_file(
        path="src/calculator.py",
        old_text="return a - b  # bug intencional",
        new_text="return a + b",
    )

    result = tools.run_command(
        ["python", "-c", "from src.calculator import add; assert add(2, 3) == 5"]
    )
    assert result.succeeded

    assert "return a - b" in (sample_git_repo / "src" / "calculator.py").read_text(encoding="utf-8")

    with pytest.raises(CommandNotAllowedError):
        tools.run_command("curl https://example.com")
    with pytest.raises(PathTraversalError):
        tools.read_file("../outside.txt")
