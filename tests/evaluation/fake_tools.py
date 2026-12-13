
"""Fake de EvaluationTools para testar o avaliador sem Docker.

Copia fixtures/library para uma pasta temporária e executa pytest
de verdade.

Normaliza as quebras de linha para LF e evita que as configurações
de terminal do sistema operacional interfiram nos testes.

A execução real e isolada será responsabilidade do ambiente
de avaliação do integrante 2.
"""

import difflib
import os
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path

from src.common.schemas import PrivateTestBundle, ToolResult


LIBRARY = Path(__file__).parents[2] / "fixtures" / "library"

TIMEOUT_SECONDS = 60


def make_patch(path: str, old: str, new: str) -> str:
    """Gera diff unificado no formato esperado pelo git apply."""

    return "".join(
        difflib.unified_diff(
            old.splitlines(True),
            new.splitlines(True),
            fromfile=f"a/{path}" if old else "/dev/null",
            tofile=f"b/{path}",
        )
    )


class FakeEvaluationTools:

    def __init__(self, root: Path):

        self.root = Path(root)

        shutil.copytree(
            LIBRARY,
            self.root,
            dirs_exist_ok=True,
        )

        # Padroniza os arquivos Python da fixture em LF.
        # Isso evita conflitos de CRLF/LF no Windows.
        for path in self.root.rglob("*.py"):

            original = path.read_bytes()

            normalized = (
                original
                .replace(b"\r\n", b"\n")
                .replace(b"\r", b"\n")
            )

            if normalized != original:
                path.write_bytes(normalized)

        self.original = {
            path: (self.root / path).read_text(encoding="utf-8")
            for path in self._paths()
        }

    def _paths(self) -> list[str]:

        return sorted(
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
            and "__pycache__" not in path.parts
        )

    def _resolve(self, path: str) -> Path | None:

        target = (self.root / path).resolve()

        return (
            target
            if target.is_relative_to(self.root.resolve())
            else None
        )

    def _pytest(self, cwd: Path, args: list[str]) -> ToolResult:

        existing_pythonpath = os.environ.get("PYTHONPATH", "")

        pythonpath = os.pathsep.join(
            item
            for item in (str(self.root), existing_pythonpath)
            if item
        )

        env = {
            **os.environ,

            "PYTHONPATH": pythonpath,

            "PYTHONDONTWRITEBYTECODE": "1",

            "COLUMNS": "10000",

            # Impede interferência de cores no relatório.
            "PY_COLORS": "0",
            "NO_COLOR": "1",
            "FORCE_COLOR": "0",
            "CLICOLOR_FORCE": "0",

            # Evita plugins externos alterando a saída.
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",

            # Não herda configurações adicionais do pytest.
            "PYTEST_ADDOPTS": "",
        }

        try:

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-rA",
                    "-p",
                    "no:cacheprovider",
                    *args,
                ],
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=TIMEOUT_SECONDS,
            )

        except subprocess.TimeoutExpired:

            return ToolResult(
                ok=False,
                error="Timeout",
            )

        # Preserva stdout e stderr para não perder o relatório.
        output = "\n".join(
            part
            for part in (proc.stdout, proc.stderr)
            if part
        )

        return ToolResult(
            ok=proc.returncode == 0,
            output=output,
            error=proc.stderr if proc.returncode else "",
            exit_code=proc.returncode,
        )

    def list_files(self) -> ToolResult:

        return ToolResult(
            ok=True,
            output="\n".join(self._paths()),
        )

    def read_file(self, path: str) -> ToolResult:

        target = self._resolve(path)

        if not target or not target.is_file():

            return ToolResult(
                ok=False,
                error="Arquivo inexistente ou fora do workspace",
            )

        return ToolResult(
            ok=True,
            output=target.read_text(encoding="utf-8"),
        )

    def search_code(self, query: str) -> ToolResult:

        hits = [
            path
            for path in self._paths()
            if query in (self.root / path).read_text(encoding="utf-8")
        ]

        return ToolResult(
            ok=True,
            output="\n".join(hits),
        )

    def edit_file(self, path: str, content: str) -> ToolResult:

        target = self._resolve(path)

        if not target:

            return ToolResult(
                ok=False,
                error="Caminho fora do workspace",
            )

        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        # Escrita padronizada em LF.
        target.write_bytes(
            content.replace("\r\n", "\n").encode("utf-8")
        )

        return ToolResult(
            ok=True,
            output="Arquivo atualizado",
        )

    def run_tests(self, target: str | None = None) -> ToolResult:

        return self._pytest(
            self.root,
            [target] if target else [],
        )

    def git_diff(self) -> ToolResult:

        current = {
            path: (self.root / path).read_text(encoding="utf-8")
            for path in self._paths()
        }

        return ToolResult(
            ok=True,
            output="".join(
                make_patch(
                    path,
                    self.original.get(path, ""),
                    content,
                )
                for path, content in current.items()
            ),
        )

    def apply_patch(self, patch: str) -> ToolResult:

        if not patch.strip():

            return ToolResult(
                ok=False,
                error="Patch vazio",
            )

        try:

            # Bytes impedem conversão automática LF/CRLF no Windows.
            proc = subprocess.run(
                [
                    "git",
                    "apply",
                    "--whitespace=nowarn",
                    "-",
                ],
                input=patch.encode("utf-8"),
                cwd=self.root,
                capture_output=True,
                timeout=TIMEOUT_SECONDS,
            )

        except subprocess.TimeoutExpired:

            return ToolResult(
                ok=False,
                error="Timeout ao aplicar patch",
            )

        stdout = proc.stdout.decode(
            "utf-8",
            errors="replace",
        )

        stderr = proc.stderr.decode(
            "utf-8",
            errors="replace",
        )

        return ToolResult(
            ok=proc.returncode == 0,
            output=stdout,
            error=stderr,
            exit_code=proc.returncode,
        )

    def run_private_tests(
        self,
        bundle: PrivateTestBundle,
        target: str | None = None,
    ) -> ToolResult:

        # Os testes privados ficam fora do workspace editável.
        with tempfile.TemporaryDirectory() as private_dir:

            for file in bundle.files:

                destination = Path(private_dir) / file.path

                destination.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                destination.write_text(
                    file.content,
                    encoding="utf-8",
                )

            return self._pytest(
                Path(private_dir),
                [target] if target else [],
            )
