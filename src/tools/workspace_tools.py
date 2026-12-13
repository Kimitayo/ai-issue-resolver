from __future__ import annotations

import fnmatch
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from src.environments.manager import EnvironmentManager
from src.environments.models import CommandResult
from src.security.guard import SandboxSecurity
from src.security.policy import SecurityPolicy

CommandExecutor = Callable[[str | Sequence[str], int | None], CommandResult]


class WorkspaceTools:
    """Ferramentas reais de inspeção, edição e execução dentro do sandbox.

    Nota: Não herda de `typing.Protocol`; respeita estruturalmente as assinaturas
    definidas em `src/common/contracts.py`.
    """

    is_mock: bool = False

    def __init__(
        self,
        workspace_root: Path | str,
        security: SandboxSecurity | None = None,
        executor: CommandExecutor | None = None,
    ) -> None:
        root = Path(workspace_root).resolve()
        self.workspace_root = root
        self.security = security or SandboxSecurity(SecurityPolicy(workspace_root=root))
        self._executor = executor

    @classmethod
    def from_environment(cls, env_manager: EnvironmentManager) -> WorkspaceTools:
        """Constrói WorkspaceTools acoplado a um EnvironmentManager ativo."""
        return cls(
            workspace_root=env_manager.workspace_path,
            security=env_manager.security,
            executor=lambda cmd, timeout=None: env_manager.execute(cmd, timeout=timeout),
        )

    def read_file(
        self,
        path: str,
        start_line: int | None = None,
        end_line: int | None = None,
    ) -> str:
        target = self.security.resolve_safe_path(path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado: {path}")

        if target.stat().st_size > self.security.policy.max_file_size_bytes:
            raise ValueError(f"Arquivo excede o limite de tamanho permitido: {path}")

        content = target.read_text(encoding="utf-8")
        if start_line is None and end_line is None:
            return self.security.sanitize_output(content)

        lines = content.splitlines()
        start_idx = max(0, (start_line or 1) - 1)
        end_idx = len(lines) if end_line is None else min(len(lines), end_line)
        sliced = "\n".join(lines[start_idx:end_idx])
        return self.security.sanitize_output(sliced)

    def write_file(self, path: str, content: str) -> str:
        encoded_size = len(content.encode("utf-8"))
        if encoded_size > self.security.policy.max_file_size_bytes:
            raise ValueError(f"Conteúdo excede o limite máximo ({encoded_size} bytes).")

        target = self.security.resolve_safe_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Arquivo gravado com sucesso: {path} ({encoded_size} bytes)"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        if not old_text:
            raise ValueError("`old_text` não pode ser vazio.")

        target = self.security.resolve_safe_path(path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado para edição: {path}")

        current = target.read_text(encoding="utf-8")
        occurrences = current.count(old_text)
        if occurrences == 0:
            raise ValueError(f"Trecho `old_text` não encontrado em {path}.")
        if occurrences > 1:
            raise ValueError(
                f"Trecho `old_text` ambíguo ({occurrences} ocorrências) em {path}. Forneça mais contexto."
            )

        updated = current.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        return f"Arquivo atualizado com sucesso: {path}"

    def delete_file(self, path: str) -> str:
        target = self.security.resolve_safe_path(path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado para remoção: {path}")
        target.unlink()
        return f"Arquivo removido: {path}"

    def list_files(
        self,
        directory: str = ".",
        pattern: str = "*",
        max_depth: int = 4,
    ) -> list[str]:
        base = self.security.resolve_safe_path(directory)
        if not base.is_dir():
            raise NotADirectoryError(f"Diretório inválido: {directory}")

        results: list[str] = []
        for item in sorted(base.rglob("*")):
            if not item.is_file():
                continue
            rel_to_base = item.relative_to(base)
            if len(rel_to_base.parts) > max_depth:
                continue
            if ".git" in item.parts or "__pycache__" in item.parts:
                continue
            if fnmatch.fnmatch(item.name, pattern):
                results.append(item.relative_to(self.workspace_root).as_posix())
        return results

    def search_code(
        self,
        query: str,
        path: str = ".",
        file_pattern: str | None = None,
    ) -> list[dict[str, Any]]:
        if not query:
            raise ValueError("A consulta de busca não pode ser vazia.")

        base = self.security.resolve_safe_path(path)
        if not base.exists():
            raise FileNotFoundError(f"Caminho de busca não encontrado: {path}")

        candidates = [base] if base.is_file() else sorted(base.rglob("*"))
        matches: list[dict[str, Any]] = []

        for candidate in candidates:
            if not candidate.is_file():
                continue
            if ".git" in candidate.parts or "__pycache__" in candidate.parts:
                continue
            if file_pattern and not fnmatch.fnmatch(candidate.name, file_pattern):
                continue
            if candidate.stat().st_size > self.security.policy.max_file_size_bytes:
                continue

            try:
                text = candidate.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue

            rel_path = candidate.relative_to(self.workspace_root).as_posix()
            for line_no, line in enumerate(text.splitlines(), start=1):
                if query in line:
                    matches.append(
                        {
                            "file": rel_path,
                            "line": line_no,
                            "content": self.security.sanitize_output(line.strip()),
                        }
                    )
        return matches

    def run_command(
        self,
        command: str | Sequence[str],
        timeout: int | None = None,
    ) -> CommandResult:
        if self._executor is None:
            raise RuntimeError(
                "Nenhum executor configurado em WorkspaceTools. Use `WorkspaceTools.from_environment()`."
            )
        return self._executor(command, timeout)

    def get_git_diff(self) -> str:
        res = self.run_command(["git", "diff"])
        return res.stdout

    def get_diff(self) -> str:
        return self.get_git_diff()
