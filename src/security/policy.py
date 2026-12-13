from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_ALLOWED_COMMANDS: frozenset[str] = frozenset(
    {
        "python",
        "python3",
        "pytest",
        "git",
        "ruff",
        "mypy",
        "ls",
        "cat",
        "head",
        "tail",
        "grep",
        "rg",
        "find",
        "wc",
        "echo",
        "mkdir",
        "cp",
        "mv",
        "rm",
    }
)

DEFAULT_BLOCKED_SEGMENTS: tuple[str, ...] = (
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
    ".git/hooks",
    ".git/config",
)

SENSITIVE_ENV_PREFIXES: tuple[str, ...] = (
    "AWS_",
    "AZURE_",
    "GCP_",
    "GOOGLE_",
    "GITHUB_",
    "OPENAI_",
    "ANTHROPIC_",
    "GEMINI_",
    "NPM_TOKEN",
    "PYPI_",
    "SECRET",
    "TOKEN",
    "PASSWORD",
)


@dataclass(frozen=True)
class SecurityPolicy:
    """Configuração imutável de restrições do ambiente isolado."""

    workspace_root: Path
    allowed_commands: frozenset[str] = field(default=DEFAULT_ALLOWED_COMMANDS)
    blocked_path_segments: tuple[str, ...] = field(default=DEFAULT_BLOCKED_SEGMENTS)
    max_file_size_bytes: int = 1_048_576  # 1 MiB
    command_timeout_seconds: int = 30
    max_output_chars: int = 20_000
    allow_network: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "workspace_root", Path(self.workspace_root).resolve())
