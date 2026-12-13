from __future__ import annotations

import os
import shutil
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path

from src.environments.models import (
    DEFAULT_SANDBOX_IMAGE,
    CommandResult,
    DockerConfig,
)
from src.security.guard import SandboxSecurity
from src.security.policy import SecurityPolicy

CONTAINER_WORKSPACE = "/workspace"

# Variáveis dependentes do sistema hospedeiro que não devem sobrescrever o ambiente do container.
_HOST_ONLY_ENV_KEYS: frozenset[str] = frozenset(
    {
        "PATH",
        "HOME",
        "PWD",
        "OLDPWD",
        "USER",
        "LOGNAME",
        "SHELL",
        "TMPDIR",
        "TEMP",
        "TMP",
        "PYTHONPATH",
    }
)


def resolve_docker_dockerfile(explicit_path: Path | str | None = None) -> Path:
    """Localiza o `docker/Dockerfile` do repositório."""
    if explicit_path is not None:
        candidate = Path(explicit_path).resolve()
    else:
        repo_root = Path(__file__).resolve().parents[2]
        candidate = repo_root / "docker" / "Dockerfile"

    if not candidate.is_file():
        raise FileNotFoundError(f"Dockerfile do sandbox não encontrado em: {candidate}")
    return candidate



def is_docker_available() -> bool:
    """Verifica se o binário docker existe e se o daemon responde"""

    # Verifica se o Docker está instalado
    if shutil.which("docker") is None:
        return False

    try:
        # Consulta o Docker Engine com tempo maior para inicialização no Windows
        probe = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        # Confirma que o daemon respondeu corretamente
        return probe.returncode == 0

    except subprocess.TimeoutExpired:
        # Evita interromper a coleta dos testes por demora do Docker
        return False

    except OSError:
        # Trata problemas de comunicação com o executável Docker
        return False



def docker_image_exists(image: str) -> bool:
    """Verifica se a imagem Docker especificada já existe localmente."""
    if shutil.which("docker") is None:
        return False
    probe = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return probe.returncode == 0


def build_sandbox_image(
    image: str = DEFAULT_SANDBOX_IMAGE,
    dockerfile: Path | str | None = None,
) -> None:
    """Constrói a imagem Docker do sandbox a partir de `docker/Dockerfile`."""
    if shutil.which("docker") is None:
        raise RuntimeError("Executável 'docker' não encontrado no PATH.")

    dockerfile_path = resolve_docker_dockerfile(dockerfile)
    context_dir = dockerfile_path.parent

    proc = subprocess.run(
        [
            "docker",
            "build",
            "-t",
            image,
            "-f",
            str(dockerfile_path),
            str(context_dir),
        ],
        capture_output=True,
        text=True,
        shell=False,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Falha ao construir imagem Docker '{image}' a partir de {dockerfile_path}: "
            f"{proc.stderr.strip()}"
        )


class LocalSandboxBackend:
    """Executa comandos diretamente como subprocessos sem shell no diretório isolado."""

    name: str = "local"

    def __init__(self, workspace: Path, security: SandboxSecurity) -> None:
        self._workspace = workspace
        self._security = security

    @property
    def container_id(self) -> str | None:
        return None

    @property
    def active_image(self) -> str | None:
        return None

    def start(self) -> None:
        return None

    def execute(
        self,
        tokens: list[str],
        rel_cwd: str,
        timeout: int,
    ) -> CommandResult:
        target_cwd = (
            self._workspace
            if rel_cwd in ("", ".")
            else self._security.resolve_safe_path(rel_cwd)
        )
        if not target_cwd.is_dir():
            raise NotADirectoryError(f"Diretório de trabalho inválido: {rel_cwd}")

        sanitized_env = self._security.build_sanitized_env()
        workspace_str = str(self._workspace)
        existing_pythonpath = sanitized_env.get("PYTHONPATH", "")
        sanitized_env["PYTHONPATH"] = (
            f"{workspace_str}{os.pathsep}{existing_pythonpath}"
            if existing_pythonpath
            else workspace_str
        )

        return _run_subprocess(
            cmd=tokens,
            cwd=target_cwd,
            env=sanitized_env,
            display_tokens=tuple(tokens),
            timeout=timeout,
            security=self._security,
        )

    def stop(self) -> None:
        return None


class DockerSandboxBackend:
    """Executa comandos dentro de um container efêmero com o workspace montado."""

    name: str = "docker"

    def __init__(
        self,
        workspace: Path,
        security: SandboxSecurity,
        sandbox_id: str,
        config: DockerConfig | None = None,
    ) -> None:
        self._workspace = workspace
        self._security = security
        self._sandbox_id = sandbox_id
        self._config = config or DockerConfig()
        self._container_id: str | None = None
        self._active_image: str = self._config.image

    @property
    def container_id(self) -> str | None:
        return self._container_id

    @property
    def active_image(self) -> str:
        return self._active_image

    def resolve_runtime_image(self) -> str:
        """Determina a imagem a usar: imagem configurada, auto-build via docker/Dockerfile ou fallback."""
        if docker_image_exists(self._config.image):
            return self._config.image

        if self._config.auto_build:
            build_sandbox_image(
                image=self._config.image,
                dockerfile=self._config.dockerfile_path,
            )
            return self._config.image

        if self._config.fallback_image:
            return self._config.fallback_image

        return self._config.image

    def build_run_command(self, image: str | None = None) -> list[str]:
        policy: SecurityPolicy = self._security.policy
        target_image = image or self._active_image
        cmd: list[str] = [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            f"ai_issue_resolver_{self._sandbox_id}",
            "--workdir",
            CONTAINER_WORKSPACE,
            "-v",
            f"{self._workspace}:{CONTAINER_WORKSPACE}:rw",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(self._config.pids_limit),
            "--memory",
            self._config.memory_limit,
            "--cpus",
            str(self._config.cpu_limit),
            "-e",
            "HOME=/tmp",
            "-e",
            f"PYTHONPATH={CONTAINER_WORKSPACE}",
            "-e",
            "GIT_CONFIG_COUNT=1",
            "-e",
            "GIT_CONFIG_KEY_0=safe.directory",
            "-e",
            f"GIT_CONFIG_VALUE_0={CONTAINER_WORKSPACE}",
        ]

        if not policy.allow_network:
            cmd.extend(["--network", "none"])

        if self._config.map_host_user and hasattr(os, "getuid") and hasattr(os, "getgid"):
            cmd.extend(["--user", f"{os.getuid()}:{os.getgid()}"])

        cmd.extend(self._config.extra_run_args)
        cmd.append(target_image)
        cmd.extend(["sh", "-c", "trap 'exit 0' TERM INT; while true; do sleep 1; done"])
        return cmd

    def build_exec_command(
        self,
        tokens: list[str],
        rel_cwd: str,
        env: Mapping[str, str],
    ) -> list[str]:
        if self._container_id is None:
            raise RuntimeError("Container Docker do sandbox não está em execução.")

        container_cwd = (
            CONTAINER_WORKSPACE
            if rel_cwd in ("", ".")
            else f"{CONTAINER_WORKSPACE}/{rel_cwd.strip('/')}"
        )
        cmd: list[str] = [
            "docker",
            "exec",
            "--workdir",
            container_cwd,
            "-e",
            "HOME=/tmp",
            "-e",
            f"PYTHONPATH={CONTAINER_WORKSPACE}",
            "-e",
            "GIT_CONFIG_COUNT=1",
            "-e",
            "GIT_CONFIG_KEY_0=safe.directory",
            "-e",
            f"GIT_CONFIG_VALUE_0={CONTAINER_WORKSPACE}",
        ]
        for key, value in sorted(env.items()):
            if key.upper() in _HOST_ONLY_ENV_KEYS:
                continue
            cmd.extend(["-e", f"{key}={value}"])

        cmd.append(self._container_id)
        cmd.extend(tokens)
        return cmd

    def start(self) -> None:
        if shutil.which("docker") is None:
            raise RuntimeError("Executável 'docker' não encontrado no PATH.")

        self._active_image = self.resolve_runtime_image()
        run_cmd = self.build_run_command(image=self._active_image)
        proc = subprocess.run(
            run_cmd,
            capture_output=True,
            text=True,
            shell=False,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Falha ao iniciar container sandbox ({self._active_image}): {proc.stderr.strip()}"
            )
        self._container_id = proc.stdout.strip()

    def execute(
        self,
        tokens: list[str],
        rel_cwd: str,
        timeout: int,
    ) -> CommandResult:
        host_cwd = (
            self._workspace
            if rel_cwd in ("", ".")
            else self._security.resolve_safe_path(rel_cwd)
        )
        if not host_cwd.is_dir():
            raise NotADirectoryError(f"Diretório de trabalho inválido: {rel_cwd}")

        sanitized_env = self._security.build_sanitized_env()
        docker_exec_cmd = self.build_exec_command(tokens, rel_cwd, sanitized_env)

        return _run_subprocess(
            cmd=docker_exec_cmd,
            cwd=self._workspace,
            env=None,
            display_tokens=tuple(tokens),
            timeout=timeout,
            security=self._security,
        )

    def stop(self) -> None:
        if not self._container_id:
            return
        container_ref = self._container_id
        self._container_id = None
        if shutil.which("docker") is not None:
            subprocess.run(
                ["docker", "rm", "-f", container_ref],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )


def _run_subprocess(
    cmd: list[str],
    cwd: Path,
    env: dict[str, str] | None,
    display_tokens: tuple[str, ...],
    timeout: int,
    security: SandboxSecurity,
) -> CommandResult:
    start = time.perf_counter()
    try:
        completed = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            shell=False,
            timeout=timeout,
            check=False,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return CommandResult(
            command=display_tokens,
            exit_code=completed.returncode,
            stdout=security.sanitize_output(completed.stdout),
            stderr=security.sanitize_output(completed.stderr),
            timed_out=False,
            duration_ms=round(elapsed_ms, 2),
        )
    except subprocess.TimeoutExpired as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        raw_out = (
            exc.stdout.decode("utf-8", errors="replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or "")
        )
        raw_err = (
            exc.stderr.decode("utf-8", errors="replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        return CommandResult(
            command=display_tokens,
            exit_code=-1,
            stdout=security.sanitize_output(raw_out),
            stderr=security.sanitize_output(
                f"{raw_err}\nCommand timed out after {timeout}s".strip()
            ),
            timed_out=True,
            duration_ms=round(elapsed_ms, 2),
        )
