"""Adaptador entre o sandbox (src/environments, src/tools) e src/common/contracts.py.

Mantém as classes originais do Integrante 2 intactas e expõe os protocolos
EnvironmentManager, WorkspaceTools e EvaluationTools esperados pelo orquestrador,
pelas três arquiteturas e pelo avaliador independente.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from src.common.schemas import (
    Architecture,
    Environment,
    IssueCase,
    PrivateTestBundle,
    ToolResult,
)
from src.environments.backends import CONTAINER_WORKSPACE
from src.environments.manager import EnvironmentManager as RawEnvironmentManager
from src.environments.models import BackendType, DockerConfig
from src.security.exceptions import SandboxSecurityError
from src.security.policy import SecurityPolicy
from src.tools.workspace_tools import WorkspaceTools as RawWorkspaceTools

CONTAINER_PRIVATE_DIR = "/private_tests"
DEFAULT_CACHE_DIR = Path(".cache") / "repos"
DEFAULT_COMMAND_TIMEOUT = 180
DEFAULT_MAX_OUTPUT_CHARS = 1_000_000
MAX_SEARCH_HITS = 200

# Filtros para execução hermética (--network none) de suítes públicas que contêm
# testes dependentes de roteamento externo (ex.: TARPIT 10.255.255.1 em psf/requests).
OFFLINE_PYTEST_FILTERS: dict[str, tuple[str, ...]] = {
    "psf/requests": ("-k", "not test_connect_timeout and not test_total_timeout_connect"),
}

_UNSAFE_TARGET_CHARS = re.compile(r"[;&|`$<>\n\r\\]")


def _sanitize_test_target(target: str | None) -> str | None:
    if target is None:
        return None
    cleaned = target.strip()
    if not cleaned:
        return None
    if cleaned.startswith("/") or cleaned.startswith("-"):
        raise ValueError(f"Alvo de teste inválido: {target!r}")
    if _UNSAFE_TARGET_CHARS.search(cleaned):
        raise ValueError(f"Caracteres não permitidos no alvo de teste: {target!r}")
    path_part = cleaned.split("::", 1)[0]
    parts = Path(path_part).parts
    if ".." in parts or "private_tests" in parts or "private_eval" in parts:
        raise ValueError(f"Alvo de teste fora da área permitida: {target!r}")
    return cleaned


def _extract_patch_paths(patch: str) -> list[str]:
    paths: list[str] = []
    old_path: str | None = None
    for line in patch.splitlines():
        if line.startswith("--- "):
            old_path = line[4:].split("\t", 1)[0].strip()
        elif line.startswith("+++ "):
            new_path = line[4:].split("\t", 1)[0].strip()
            raw = old_path if new_path == "/dev/null" else new_path
            if raw and raw != "/dev/null":
                cleaned = raw.removeprefix("a/").removeprefix("b/")
                paths.append(cleaned)
    return paths


class RepoCache:
    """Cache local de clones Git no host (etapa privilegiada antes de cortar a rede)."""

    def __init__(self, cache_dir: Path | str = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = Path(cache_dir).resolve()

    def ensure(self, repository: str, base_commit: str) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        slug = repository.replace("/", "__")
        dest = self.cache_dir / slug

        if not (dest / ".git").exists():
            url = f"https://github.com/{repository}.git"
            proc = subprocess.run(
                ["git", "clone", url, str(dest)],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"Falha ao clonar {url}: {proc.stderr.strip() or proc.stdout.strip()}"
                )

        has_commit = subprocess.run(
            ["git", "cat-file", "-e", f"{base_commit}^{{commit}}"],
            cwd=dest,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if has_commit.returncode != 0:
            fetched = subprocess.run(
                ["git", "fetch", "origin", base_commit],
                cwd=dest,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if fetched.returncode != 0:
                subprocess.run(
                    ["git", "fetch", "--all", "--tags"],
                    cwd=dest,
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                )

        return dest


@dataclass
class _ActiveSandbox:
    env: Environment
    repository: str
    manager: RawEnvironmentManager
    raw_tools: RawWorkspaceTools
    backend: BackendType
    private_dir: Path | None
    timeout_seconds: int


class SandboxWorkspaceTools:
    """Implementa src.common.contracts.WorkspaceTools sobre o sandbox real."""

    def __init__(self, active: _ActiveSandbox) -> None:
        self._active = active

    def list_files(self) -> ToolResult:
        try:
            files = self._active.raw_tools.list_files(max_depth=12)
            return ToolResult(ok=True, output="\n".join(files))
        except Exception as exc:
            return ToolResult(ok=False, error=str(exc))

    def read_file(self, path: str) -> ToolResult:
        try:
            content = self._active.raw_tools.read_file(path)
            return ToolResult(ok=True, output=content)
        except Exception as exc:
            return ToolResult(ok=False, error=str(exc))

    def search_code(self, query: str) -> ToolResult:
        try:
            hits = self._active.raw_tools.search_code(query)
            files = list(dict.fromkeys(item["file"] for item in hits))[:MAX_SEARCH_HITS]
            return ToolResult(ok=True, output="\n".join(files))
        except Exception as exc:
            return ToolResult(ok=False, error=str(exc))

    def edit_file(self, path: str, content: str) -> ToolResult:
        try:
            target = self._active.manager.security.resolve_safe_path(path)
            is_new = not target.exists()
            normalized = content.replace("\r\n", "\n")
            msg = self._active.raw_tools.write_file(path, normalized)
            if is_new and (self._active.manager.workspace_path / ".git").exists():
                self._active.manager.execute(["git", "add", "-N", path])
            return ToolResult(ok=True, output=msg)
        except Exception as exc:
            return ToolResult(ok=False, error=str(exc))

    def _pytest_args(
        self,
        target: str | None,
        extra_args: tuple[str, ...] = (),
    ) -> list[str]:
        args = [
            "python",
            "-m",
            "pytest",
            "-q",
            "-rA",
            "--color=no",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
            *extra_args,
        ]
        if target:
            args.append(target)
        return args

    def _run_pytest_local(
        self,
        cwd: Path,
        target: str | None,
        extra_args: tuple[str, ...] = (),
    ) -> ToolResult:
        workspace = self._active.manager.workspace_path
        src_dir = workspace / "src"
        py_entries = [str(workspace)]
        if src_dir.is_dir():
            py_entries.insert(0, str(src_dir))
        existing_py = os.environ.get("PYTHONPATH", "")
        if existing_py:
            py_entries.append(existing_py)

        env = self._active.manager.security.build_sanitized_env()
        env.update(
            {
                "PYTHONPATH": os.pathsep.join(py_entries),
                "COLUMNS": "10000",
                "PY_COLORS": "0",
                "NO_COLOR": "1",
                "FORCE_COLOR": "0",
                "CLICOLOR_FORCE": "0",
                "PYTEST_ADDOPTS": "",
            }
        )

        cmd = [sys.executable, *self._pytest_args(target, extra_args)[1:]]
        try:
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                timeout=self._active.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(ok=False, error="Timeout ao executar pytest", exit_code=None)

        combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
        sanitized = self._active.manager.security.sanitize_output(combined)
        return ToolResult(
            ok=proc.returncode == 0,
            output=sanitized,
            error=self._active.manager.security.sanitize_output(proc.stderr)
            if proc.returncode
            else "",
            exit_code=proc.returncode,
        )

    def _run_pytest_docker(
        self,
        container_workdir: str,
        target: str | None,
        extra_args: tuple[str, ...] = (),
    ) -> ToolResult:
        info = self._active.manager.info
        if info is None or not info.container_id:
            return ToolResult(ok=False, error="Container Docker do sandbox não está ativo.")

        cmd = [
            "docker",
            "exec",
            "--workdir",
            container_workdir,
            "-e",
            "HOME=/tmp",
            "-e",
            f"PYTHONPATH={CONTAINER_WORKSPACE}/src:{CONTAINER_WORKSPACE}",
            "-e",
            "COLUMNS=10000",
            "-e",
            "PY_COLORS=0",
            "-e",
            "NO_COLOR=1",
            "-e",
            "FORCE_COLOR=0",
            "-e",
            "CLICOLOR_FORCE=0",
            "-e",
            "PYTEST_ADDOPTS=",
            info.container_id,
            *self._pytest_args(target, extra_args),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                timeout=self._active.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(ok=False, error="Timeout ao executar pytest no container", exit_code=None)

        combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
        sanitized = self._active.manager.security.sanitize_output(combined)
        return ToolResult(
            ok=proc.returncode == 0,
            output=sanitized,
            error=self._active.manager.security.sanitize_output(proc.stderr)
            if proc.returncode
            else "",
            exit_code=proc.returncode,
        )

    def run_tests(self, target: str | None = None) -> ToolResult:
        try:
            clean_target = _sanitize_test_target(target)
        except ValueError as exc:
            return ToolResult(ok=False, error=str(exc))

        extra_args = (
            OFFLINE_PYTEST_FILTERS.get(self._active.repository, ())
            if clean_target is None
            else ()
        )
        if self._active.backend == "docker":
            return self._run_pytest_docker(CONTAINER_WORKSPACE, clean_target, extra_args)
        return self._run_pytest_local(self._active.manager.workspace_path, clean_target, extra_args)

    def git_diff(self) -> ToolResult:
        try:
            res = self._active.manager.execute(["git", "diff"])
            if res.timed_out:
                return ToolResult(ok=False, error=res.stderr or "Timeout em git diff", exit_code=None)
            return ToolResult(
                ok=res.succeeded,
                output=res.stdout,
                error=res.stderr if not res.succeeded else "",
                exit_code=res.exit_code,
            )
        except Exception as exc:
            return ToolResult(ok=False, error=str(exc))


class SandboxEvaluationTools(SandboxWorkspaceTools):
    """Interface privilegiada (EvaluationTools), nunca fornecida aos resolvedores."""

    def apply_patch(self, patch: str) -> ToolResult:
        if not patch.strip():
            return ToolResult(ok=False, error="Patch vazio")

        paths = _extract_patch_paths(patch)
        if not paths:
            return ToolResult(ok=False, error="Patch sem arquivos válidos")

        for rel in paths:
            try:
                self._active.manager.security.resolve_safe_path(rel)
            except SandboxSecurityError as exc:
                return ToolResult(ok=False, error=f"Caminho bloqueado no patch: {exc}")

        normalized_patch = patch.replace("\r\n", "\n")
        if not normalized_patch.endswith("\n"):
            normalized_patch += "\n"

        if self._active.backend == "docker":
            if self._active.private_dir is None or self._active.manager.info is None:
                return ToolResult(ok=False, error="Sandbox de avaliação não inicializado")
            patch_name = f"_patch_{uuid.uuid4().hex[:8]}.diff"
            host_patch = self._active.private_dir / patch_name
            host_patch.write_bytes(normalized_patch.encode("utf-8"))
            try:
                proc = subprocess.run(
                    [
                        "docker",
                        "exec",
                        "--workdir",
                        CONTAINER_WORKSPACE,
                        "-e",
                        "HOME=/tmp",
                        self._active.manager.info.container_id or "",
                        "git",
                        "apply",
                        "--whitespace=nowarn",
                        f"{CONTAINER_PRIVATE_DIR}/{patch_name}",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    shell=False,
                    timeout=self._active.timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return ToolResult(ok=False, error="Timeout ao aplicar patch", exit_code=None)
            finally:
                host_patch.unlink(missing_ok=True)

            return ToolResult(
                ok=proc.returncode == 0,
                output=proc.stdout,
                error=proc.stderr if proc.returncode else "",
                exit_code=proc.returncode,
            )

        try:
            proc = subprocess.run(
                ["git", "apply", "--whitespace=nowarn", "-"],
                input=normalized_patch.encode("utf-8"),
                cwd=self._active.manager.workspace_path,
                capture_output=True,
                shell=False,
                timeout=self._active.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(ok=False, error="Timeout ao aplicar patch", exit_code=None)

        return ToolResult(
            ok=proc.returncode == 0,
            output=proc.stdout.decode("utf-8", errors="replace"),
            error=proc.stderr.decode("utf-8", errors="replace") if proc.returncode else "",
            exit_code=proc.returncode,
        )

    def run_private_tests(
        self,
        bundle: PrivateTestBundle,
        target: str | None = None,
    ) -> ToolResult:
        try:
            clean_target = _sanitize_test_target(target)
        except ValueError as exc:
            return ToolResult(ok=False, error=str(exc))

        if self._active.private_dir is None:
            return ToolResult(ok=False, error="Diretório de testes privados não configurado")

        run_id = f"run_{uuid.uuid4().hex[:10]}"
        run_dir = self._active.private_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        try:
            for item in bundle.files:
                dest = (run_dir / item.path).resolve()
                if not dest.is_relative_to(run_dir.resolve()):
                    return ToolResult(ok=False, error=f"Caminho privado inválido: {item.path}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(item.content.replace("\r\n", "\n"), encoding="utf-8")

            if self._active.backend == "docker":
                return self._run_pytest_docker(
                    f"{CONTAINER_PRIVATE_DIR}/{run_id}",
                    clean_target,
                )
            return self._run_pytest_local(run_dir, clean_target)
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)


class SandboxEnvironmentManager:
    """Implementa src.common.contracts.EnvironmentManager sobre o sandbox do Integrante 2."""

    def __init__(
        self,
        *,
        backend: BackendType = "docker",
        base_temp_dir: Path | str | None = None,
        cache_dir: Path | str = DEFAULT_CACHE_DIR,
        local_repos: Mapping[str, Path | str] | None = None,
        docker_config: DockerConfig | None = None,
        command_timeout_seconds: int = DEFAULT_COMMAND_TIMEOUT,
        max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
    ) -> None:
        self._backend: BackendType = backend
        self._base_temp_dir = Path(base_temp_dir).resolve() if base_temp_dir else None
        self._repo_cache = RepoCache(cache_dir)
        self._local_repos = {k: Path(v).resolve() for k, v in (local_repos or {}).items()}
        self._docker_config = docker_config or DockerConfig()
        self._command_timeout_seconds = command_timeout_seconds
        self._max_output_chars = max_output_chars
        self._active: dict[str, _ActiveSandbox] = {}

    @staticmethod
    def _restore_clean_git_tree(raw_manager: RawEnvironmentManager, commit: str) -> None:
        status = raw_manager.execute(["git", "status", "--porcelain"])
        if not status.stdout.strip():
            return
        workspace = raw_manager.workspace_path
        for line in status.stdout.splitlines():
            rel = line[3:].strip()
            if not rel:
                continue
            target = (workspace / rel).resolve()
            if target.is_relative_to(workspace.resolve()) and target.is_dir() and not target.is_symlink():
                shutil.rmtree(target, ignore_errors=True)
        raw_manager.execute(["git", "checkout", "-f", commit])
        raw_manager.execute(["git", "clean", "-fd"])

    def _resolve_repo_source(self, case: IssueCase) -> Path:
        if case.case_id in self._local_repos:
            return self._local_repos[case.case_id]
        if case.repository in self._local_repos:
            return self._local_repos[case.repository]
        return self._repo_cache.ensure(case.repository, case.base_commit)

    def prepare(
        self,
        case: IssueCase,
        architecture: Architecture | Literal["evaluation"],
    ) -> Environment:
        source = self._resolve_repo_source(case)
        workspace_id = f"{case.case_id}-{architecture}-{uuid.uuid4().hex[:8]}"

        private_dir: Path | None = None
        docker_cfg = self._docker_config
        if architecture == "evaluation":
            if self._base_temp_dir is not None:
                self._base_temp_dir.mkdir(parents=True, exist_ok=True)
            private_dir = Path(
                tempfile.mkdtemp(prefix=f"priv_{workspace_id}_", dir=self._base_temp_dir)
            ).resolve()
            if self._backend == "docker":
                # Diretório de testes privados montado somente-leitura e apenas na avaliação
                docker_cfg = DockerConfig(
                    image=self._docker_config.image,
                    fallback_image=self._docker_config.fallback_image,
                    auto_build=self._docker_config.auto_build,
                    dockerfile_path=self._docker_config.dockerfile_path,
                    memory_limit=self._docker_config.memory_limit,
                    cpu_limit=self._docker_config.cpu_limit,
                    pids_limit=self._docker_config.pids_limit,
                    map_host_user=self._docker_config.map_host_user,
                    extra_run_args=(
                        *self._docker_config.extra_run_args,
                        "-v",
                        f"{private_dir}:{CONTAINER_PRIVATE_DIR}:ro",
                    ),
                )

        policy_template = SecurityPolicy(
            workspace_root=Path("."),
            command_timeout_seconds=self._command_timeout_seconds,
            max_output_chars=self._max_output_chars,
            allow_network=False,
        )
        raw_manager = RawEnvironmentManager(
            base_temp_dir=self._base_temp_dir,
            policy_template=policy_template,
            backend=self._backend,
            docker_config=docker_cfg,
        )

        try:
            branch_or_commit = case.base_commit if (source / ".git").exists() else None
            raw_manager.setup(source, branch_or_commit=branch_or_commit)
            if branch_or_commit is not None:
                # shutil.copytree(symlinks=False) desfaz symlinks versionados (ex.: certs em psf/requests),
                # sujando o git diff inicial. Removemos os diretórios expandidos e restauramos via git.
                self._restore_clean_git_tree(raw_manager, branch_or_commit)
            raw_tools = RawWorkspaceTools.from_environment(raw_manager)
        except Exception:
            raw_manager.cleanup()
            if private_dir is not None and private_dir.exists():
                shutil.rmtree(private_dir, ignore_errors=True)
            raise

        env = Environment(
            workspace_id=workspace_id,
            case_id=case.case_id,
            architecture=architecture,
        )
        self._active[workspace_id] = _ActiveSandbox(
            env=env,
            repository=case.repository,
            manager=raw_manager,
            raw_tools=raw_tools,
            backend=self._backend,
            private_dir=private_dir,
            timeout_seconds=self._command_timeout_seconds,
        )
        return env

    def tools(self, env: Environment) -> SandboxWorkspaceTools:
        active = self._active[env.workspace_id]
        return SandboxWorkspaceTools(active)

    def evaluation_tools(self, env: Environment) -> SandboxEvaluationTools:
        if env.architecture != "evaluation":
            raise PermissionError("Ferramentas de avaliação só em workspace de avaliação")
        active = self._active[env.workspace_id]
        return SandboxEvaluationTools(active)

    def cleanup(self, env: Environment) -> None:
        active = self._active.pop(env.workspace_id, None)
        if active is None:
            return
        try:
            active.manager.cleanup()
        finally:
            if active.private_dir is not None and active.private_dir.exists():
                shutil.rmtree(active.private_dir, ignore_errors=True)
