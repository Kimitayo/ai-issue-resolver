from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

BackendType = Literal["local", "docker"]

DEFAULT_SANDBOX_IMAGE = "ai-issue-resolver-sandbox:latest"
FALLBACK_SANDBOX_IMAGE = "python:3.12-slim"


@dataclass(frozen=True)
class CommandResult:
    """Resultado estruturado da execução de um comando no sandbox."""

    command: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    duration_ms: float = 0.0

    @property
    def succeeded(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


@dataclass(frozen=True)
class DockerConfig:
    """Parâmetros de hardening, build e recursos para o sandbox baseado em container."""

    image: str = DEFAULT_SANDBOX_IMAGE
    fallback_image: str | None = FALLBACK_SANDBOX_IMAGE
    dockerfile_path: Path | None = None
    auto_build: bool = False
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    pids_limit: int = 128
    map_host_user: bool = True
    extra_run_args: tuple[str, ...] = ()


@dataclass(frozen=True)
class EnvironmentInfo:
    """Metadados do sandbox ativo."""

    sandbox_id: str
    workspace_path: Path
    source_path: Path
    branch_or_commit: str | None = None
    backend: BackendType = "local"
    container_id: str | None = None
    docker_image: str | None = None
