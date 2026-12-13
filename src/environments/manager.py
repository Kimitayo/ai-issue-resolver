from __future__ import annotations

import shutil
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType

from src.environments.backends import DockerSandboxBackend, LocalSandboxBackend
from src.environments.models import BackendType, CommandResult, DockerConfig, EnvironmentInfo
from src.security.guard import SandboxSecurity
from src.security.policy import SecurityPolicy

_IGNORE_PATTERNS = shutil.ignore_patterns(
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
)


class EnvironmentManager:
    """Gerencia o ciclo de vida de sandboxes (local ou Docker) para resolução de issues.

    Mantém assinaturas compatíveis com `src/common/contracts.py` sem herdar `Protocol`.
    """

    def __init__(
        self,
        base_temp_dir: Path | str | None = None,
        policy_template: SecurityPolicy | None = None,
        backend: BackendType = "local",
        docker_config: DockerConfig | None = None,
    ) -> None:
        if backend not in ("local", "docker"):
            raise ValueError(f"Backend de sandbox inválido: {backend!r}. Use 'local' ou 'docker'.")

        self._base_temp_dir = Path(base_temp_dir).resolve() if base_temp_dir else None
        self._policy_template = policy_template
        self._backend_type: BackendType = backend
        self._docker_config = docker_config or DockerConfig()

        self._sandbox_root: Path | None = None
        self._workspace_path: Path | None = None
        self._security: SandboxSecurity | None = None
        self._backend: LocalSandboxBackend | DockerSandboxBackend | None = None
        self._info: EnvironmentInfo | None = None

    @property
    def workspace_path(self) -> Path:
        if self._workspace_path is None:
            raise RuntimeError("Sandbox não inicializado. Chame `setup()` antes de operar.")
        return self._workspace_path

    @property
    def security(self) -> SandboxSecurity:
        if self._security is None:
            raise RuntimeError("Sandbox não inicializado. Chame `setup()` antes de operar.")
        return self._security

    @property
    def info(self) -> EnvironmentInfo | None:
        return self._info

    def setup(
        self,
        repo_path: Path | str,
        branch_or_commit: str | None = None,
    ) -> Path:
        """Cria cópia isolada do repositório, inicializa o backend e aplica políticas."""
        if self._sandbox_root is not None:
            self.cleanup()

        source = Path(repo_path).resolve()
        if not source.exists() or not source.is_dir():
            raise FileNotFoundError(f"Repositório de origem inválido: {source}")

        if self._base_temp_dir is not None:
            self._base_temp_dir.mkdir(parents=True, exist_ok=True)

        sandbox_id = f"sbx_{uuid.uuid4().hex[:12]}"
        sandbox_root = Path(
            tempfile.mkdtemp(prefix=f"{sandbox_id}_", dir=self._base_temp_dir)
        ).resolve()
        workspace = sandbox_root / "workspace"

        try:
            shutil.copytree(source, workspace, symlinks=False, ignore=_IGNORE_PATTERNS)
            policy = self._build_policy(workspace)
            security = SandboxSecurity(policy)

            backend: LocalSandboxBackend | DockerSandboxBackend
            if self._backend_type == "docker":
                backend = DockerSandboxBackend(
                    workspace=workspace,
                    security=security,
                    sandbox_id=sandbox_id,
                    config=self._docker_config,
                )
            else:
                backend = LocalSandboxBackend(workspace=workspace, security=security)

            backend.start()

            self._sandbox_root = sandbox_root
            self._workspace_path = workspace
            self._security = security
            self._backend = backend
            self._info = EnvironmentInfo(
                sandbox_id=sandbox_id,
                workspace_path=workspace,
                source_path=source,
                branch_or_commit=branch_or_commit,
                backend=self._backend_type,
                container_id=backend.container_id,
                docker_image=backend.active_image,
            )

            if branch_or_commit and (workspace / ".git").exists():
                checkout = self.execute(["git", "checkout", branch_or_commit])
                if not checkout.succeeded:
                    raise RuntimeError(
                        f"Falha ao fazer checkout de '{branch_or_commit}': {checkout.stderr}"
                    )

            return workspace
        except Exception:
            self.cleanup()
            if sandbox_root.exists():
                shutil.rmtree(sandbox_root, ignore_errors=True)
            raise

    def _build_policy(self, workspace: Path) -> SecurityPolicy:
        if self._policy_template is None:
            return SecurityPolicy(workspace_root=workspace)
        return SecurityPolicy(
            workspace_root=workspace,
            allowed_commands=self._policy_template.allowed_commands,
            blocked_path_segments=self._policy_template.blocked_path_segments,
            max_file_size_bytes=self._policy_template.max_file_size_bytes,
            command_timeout_seconds=self._policy_template.command_timeout_seconds,
            max_output_chars=self._policy_template.max_output_chars,
            allow_network=self._policy_template.allow_network,
        )

    def execute(
        self,
        command: str | Sequence[str],
        timeout: int | None = None,
        cwd: str | None = None,
    ) -> CommandResult:
        """Valida e executa um comando no backend ativo (local ou Docker)."""
        if self._backend is None:
            raise RuntimeError("Sandbox não inicializado. Chame `setup()` antes de operar.")

        tokens = self.security.validate_command(command)
        rel_cwd = "."
        if cwd is not None:
            resolved = self.security.resolve_safe_path(cwd)
            rel_cwd = resolved.relative_to(self.workspace_path).as_posix()

        effective_timeout = timeout or self.security.policy.command_timeout_seconds
        return self._backend.execute(
            tokens=tokens,
            rel_cwd=rel_cwd,
            timeout=effective_timeout,
        )

    def get_diff(self) -> str:
        """Retorna o diff unificado das alterações realizadas no sandbox."""
        if not (self.workspace_path / ".git").exists():
            return ""
        res = self.execute(["git", "diff"])
        return res.stdout

    def reset(self) -> None:
        """Descarta alterações não commitadas no sandbox."""
        if (self.workspace_path / ".git").exists():
            self.execute(["git", "checkout", "--", "."])
            self.execute(["git", "clean", "-fd"])

    def cleanup(self) -> None:
        """Encerra o container (se houver) e remove o diretório temporário do sandbox."""
        if self._backend is not None:
            self._backend.stop()
        if self._sandbox_root is not None and self._sandbox_root.exists():
            shutil.rmtree(self._sandbox_root, ignore_errors=True)

        self._backend = None
        self._sandbox_root = None
        self._workspace_path = None
        self._security = None
        self._info = None

    def teardown(self) -> None:
        """Alias de compatibilidade para `cleanup()`."""
        self.cleanup()

    def __enter__(self) -> EnvironmentManager:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.cleanup()
