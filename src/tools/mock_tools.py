from __future__ import annotations

import fnmatch
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any

from src.environments.models import CommandResult


class MockTools:
    """Dublê em memória de WorkspaceTools EXCLUSIVO para desenvolvimento local e isolamento de agentes.

    AVISO: Mocks não aprovam testes de integração/aceitação nem representam execução real
    de filesystem, Git ou subprocessos.
    """

    is_mock: bool = True

    def __init__(
        self,
        initial_files: dict[str, str] | None = None,
        canned_results: dict[str, CommandResult] | None = None,
    ) -> None:
        self.files: dict[str, str] = {
            self._normalize(path): content for path, content in (initial_files or {}).items()
        }
        self.canned_results: dict[str, CommandResult] = dict(canned_results or {})
        self.call_log: list[dict[str, Any]] = []

    @staticmethod
    def _normalize(path: str) -> str:
        norm = PurePosixPath(path).as_posix().lstrip("./")
        if norm.startswith("..") or norm.startswith("/"):
            raise PermissionError(f"Caminho inválido no MockTools: {path}")
        return norm

    def read_file(
        self,
        path: str,
        start_line: int | None = None,
        end_line: int | None = None,
    ) -> str:
        norm = self._normalize(path)
        self.call_log.append({"method": "read_file", "path": norm})
        if norm not in self.files:
            raise FileNotFoundError(f"[MOCK] Arquivo inexistente: {path}")
        content = self.files[norm]
        if start_line is None and end_line is None:
            return content
        lines = content.splitlines()
        start_idx = max(0, (start_line or 1) - 1)
        end_idx = len(lines) if end_line is None else min(len(lines), end_line)
        return "\n".join(lines[start_idx:end_idx])

    def write_file(self, path: str, content: str) -> str:
        norm = self._normalize(path)
        self.call_log.append({"method": "write_file", "path": norm})
        self.files[norm] = content
        return f"[MOCK] Arquivo gravado: {norm}"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        norm = self._normalize(path)
        self.call_log.append({"method": "edit_file", "path": norm})
        if norm not in self.files:
            raise FileNotFoundError(f"[MOCK] Arquivo inexistente: {path}")
        if self.files[norm].count(old_text) != 1:
            raise ValueError(f"[MOCK] Falha ao aplicar edição única em: {path}")
        self.files[norm] = self.files[norm].replace(old_text, new_text, 1)
        return f"[MOCK] Arquivo editado: {norm}"

    def delete_file(self, path: str) -> str:
        norm = self._normalize(path)
        self.call_log.append({"method": "delete_file", "path": norm})
        if norm not in self.files:
            raise FileNotFoundError(f"[MOCK] Arquivo inexistente: {path}")
        del self.files[norm]
        return f"[MOCK] Arquivo removido: {norm}"

    def list_files(
        self,
        directory: str = ".",
        pattern: str = "*",
        max_depth: int = 4,
    ) -> list[str]:
        prefix = "" if directory in (".", "./", "") else self._normalize(directory) + "/"
        self.call_log.append({"method": "list_files", "directory": directory, "pattern": pattern})
        matched: list[str] = []
        for file_path in sorted(self.files):
            if prefix and not file_path.startswith(prefix):
                continue
            rel = file_path[len(prefix) :]
            if len(PurePosixPath(rel).parts) > max_depth:
                continue
            if fnmatch.fnmatch(PurePosixPath(file_path).name, pattern):
                matched.append(file_path)
        return matched

    def search_code(
        self,
        query: str,
        path: str = ".",
        file_pattern: str | None = None,
    ) -> list[dict[str, Any]]:
        self.call_log.append({"method": "search_code", "query": query, "path": path})
        results: list[dict[str, Any]] = []
        for file_path, content in sorted(self.files.items()):
            if file_pattern and not fnmatch.fnmatch(PurePosixPath(file_path).name, file_pattern):
                continue
            for idx, line in enumerate(content.splitlines(), start=1):
                if query in line:
                    results.append({"file": file_path, "line": idx, "content": line.strip()})
        return results

    def run_command(
        self,
        command: str | Sequence[str],
        timeout: int | None = None,
    ) -> CommandResult:
        cmd_key = command if isinstance(command, str) else " ".join(command)
        self.call_log.append({"method": "run_command", "command": cmd_key, "timeout": timeout})
        if cmd_key in self.canned_results:
            return self.canned_results[cmd_key]
        tokens = tuple(command.split()) if isinstance(command, str) else tuple(command)
        return CommandResult(
            command=tokens,
            exit_code=0,
            stdout=f"[MOCK] simulated output for: {cmd_key}",
            stderr="",
        )

    def get_git_diff(self) -> str:
        self.call_log.append({"method": "get_git_diff"})
        return "[MOCK] diff simulado"

    def get_diff(self) -> str:
        return self.get_git_diff()
