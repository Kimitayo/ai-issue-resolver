from __future__ import annotations

import os
import re
import shlex
from collections.abc import Mapping, Sequence
from pathlib import Path

from src.security.exceptions import CommandNotAllowedError, PathTraversalError
from src.security.policy import SENSITIVE_ENV_PREFIXES, SecurityPolicy

_SHELL_METACHARACTERS = re.compile(r"[;&|`$<>]|\$\(|`|\n|\r")
_SECRET_VALUE_PATTERN = re.compile(
    r"(?i)(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{20,})"
)


class SandboxSecurity:
    """Aplica validação de caminhos, comandos e sanitização de ambiente/saída."""

    def __init__(self, policy: SecurityPolicy) -> None:
        self.policy = policy
        self._root = policy.workspace_root.resolve()

    def resolve_safe_path(self, relative_path: str | Path) -> Path:
        raw = Path(relative_path)
        if raw.is_absolute():
            raise PathTraversalError(f"Caminho absoluto não permitido no sandbox: {relative_path}")

        candidate = (self._root / raw).resolve()
        if not candidate.is_relative_to(self._root):
            raise PathTraversalError(f"Acesso fora do workspace bloqueado: {relative_path}")

        rel_posix = candidate.relative_to(self._root).as_posix()
        for blocked in self.policy.blocked_path_segments:
            if rel_posix == blocked or rel_posix.startswith(f"{blocked}/") or f"/{blocked}" in f"/{rel_posix}":
                raise PathTraversalError(f"Acesso a caminho sensível bloqueado: {relative_path}")

        return candidate

    def validate_command(self, command: str | Sequence[str]) -> list[str]:
        if isinstance(command, str):
            stripped = command.strip()
            if not stripped:
                raise CommandNotAllowedError("Comando vazio não é permitido.")
            if _SHELL_METACHARACTERS.search(stripped):
                raise CommandNotAllowedError(
                    f"Operadores de encadeamento/redirecionamento de shell bloqueados: {command!r}"
                )
            try:
                tokens = shlex.split(stripped)
            except ValueError as exc:
                raise CommandNotAllowedError(f"Sintaxe de comando inválida: {exc}") from exc
        else:
            tokens = [str(token) for token in command if str(token)]

        if not tokens:
            raise CommandNotAllowedError("Nenhum executável especificado.")

        executable = Path(tokens[0]).name
        if executable not in self.policy.allowed_commands:
            raise CommandNotAllowedError(
                f"Executável '{executable}' fora da allowlist do sandbox."
            )

        self._validate_arguments(executable, tokens[1:])
        return tokens

    def _validate_arguments(self, executable: str, args: list[str]) -> None:
        joined = " ".join(args)
        if executable == "git" and args:
            blocked_git_subcommands = {"push", "remote", "clone", "fetch", "submodule"}
            if args[0] in blocked_git_subcommands and not self.policy.allow_network:
                raise CommandNotAllowedError(f"Subcomando git '{args[0]}' bloqueado sem rede.")

        if executable == "rm":
            for arg in args:
                if arg.startswith("/") or ".." in Path(arg).parts:
                    raise CommandNotAllowedError(f"Alvo inseguro para 'rm': {arg}")

        if ".." in joined.split():
            raise CommandNotAllowedError("Referência direta a '..' bloqueada nos argumentos.")

    def build_sanitized_env(self, base_env: Mapping[str, str] | None = None) -> dict[str, str]:
        source = os.environ if base_env is None else base_env
        clean_env: dict[str, str] = {}
        for key, value in source.items():
            upper_key = key.upper()
            if any(
                upper_key.startswith(prefix) or prefix in upper_key
                for prefix in SENSITIVE_ENV_PREFIXES
            ):
                continue
            clean_env[key] = value

        clean_env["PYTHONDONTWRITEBYTECODE"] = "1"
        clean_env["GIT_TERMINAL_PROMPT"] = "0"
        return clean_env

    def sanitize_output(self, output: str) -> str:
        redacted = _SECRET_VALUE_PATTERN.sub("[REDACTED_SECRET]", output)
        if len(redacted) > self.policy.max_output_chars:
            half = self.policy.max_output_chars // 2
            omitted = len(redacted) - self.policy.max_output_chars
            return (
                f"{redacted[:half]}\n"
                f"... [OUTPUT TRUNCATED: {omitted} chars omitted] ...\n"
                f"{redacted[-half:]}"
            )
        return redacted
