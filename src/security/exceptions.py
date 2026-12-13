from __future__ import annotations


class SandboxSecurityError(PermissionError):
    """Erro base para violações de isolamento do sandbox."""


class PathTraversalError(SandboxSecurityError):
    """Tentativa de acesso fora da raiz permitida do workspace ou a arquivo bloqueado."""


class CommandNotAllowedError(SandboxSecurityError):
    """Comando, operador de shell ou argumento bloqueado pela política de segurança."""
