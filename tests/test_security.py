from __future__ import annotations

from pathlib import Path

import pytest

from src.security.exceptions import CommandNotAllowedError, PathTraversalError
from src.security.guard import SandboxSecurity


def test_blocks_path_traversal_and_absolute_paths(security_guard: SandboxSecurity) -> None:
    with pytest.raises(PathTraversalError):
        security_guard.resolve_safe_path("../outside.txt")

    with pytest.raises(PathTraversalError):
        security_guard.resolve_safe_path("/etc/passwd")


def test_blocks_symlink_escape(security_guard: SandboxSecurity, tmp_path: Path) -> None:
    outside_file = tmp_path / "secret.txt"
    outside_file.write_text("top-secret", encoding="utf-8")

    escape_link = security_guard.policy.workspace_root / "escape.txt"
    escape_link.symlink_to(outside_file)

    with pytest.raises(PathTraversalError):
        security_guard.resolve_safe_path("escape.txt")


def test_blocks_sensitive_files(security_guard: SandboxSecurity) -> None:
    with pytest.raises(PathTraversalError):
        security_guard.resolve_safe_path(".env")


def test_blocks_shell_injection_and_disallowed_commands(security_guard: SandboxSecurity) -> None:
    with pytest.raises(CommandNotAllowedError):
        security_guard.validate_command("pytest; cat /etc/passwd")

    with pytest.raises(CommandNotAllowedError):
        security_guard.validate_command("curl https://evil.example.com")

    with pytest.raises(CommandNotAllowedError):
        security_guard.validate_command("git push origin main")


def test_scrubs_sensitive_env_vars_and_redacts_tokens(security_guard: SandboxSecurity) -> None:
    env = security_guard.build_sanitized_env(
        {"PATH": "/usr/bin", "GITHUB_TOKEN": "ghp_123456789012345678901234", "LANG": "C.UTF-8"}
    )
    assert "GITHUB_TOKEN" not in env
    assert env["PATH"] == "/usr/bin"

    cleaned = security_guard.sanitize_output("Leaked ghp_123456789012345678901234 in log")
    assert "ghp_123456789012345678901234" not in cleaned
    assert "[REDACTED_SECRET]" in cleaned
