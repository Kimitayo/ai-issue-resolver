"""Fake de EvaluationTools para testar o avaliador sem Docker.

Copia fixtures/library para uma pasta temporária e roda pytest de verdade, para que
patch bom e patch ruim deem resultados diferentes. Não isola nada: serve só para a
fixture, cujo código é nosso. A execução real e isolada é do integrante 2.

Formato de saída de run_private_tests: texto do `pytest -rA` (linhas
"PASSED arquivo::teste" e "FAILED arquivo::teste - Erro: mensagem"), sem plugin extra.
"""
import difflib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from src.common.schemas import PrivateTestBundle, ToolResult

LIBRARY = Path(__file__).parents[2] / 'fixtures' / 'library'
TIMEOUT_SECONDS = 60


def make_patch(path: str, old: str, new: str) -> str:
    """Diff unificado no formato do git diff (arquivo novo vem de /dev/null)."""
    return ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                        fromfile=f'a/{path}' if old else '/dev/null', tofile=f'b/{path}'))


class FakeEvaluationTools:
    def __init__(self, root: Path):
        self.root = Path(root)
        shutil.copytree(LIBRARY, self.root, dirs_exist_ok=True)
        self.original = {p: (self.root / p).read_text() for p in self._paths()}

    def _paths(self) -> list[str]:
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob('*')
                      if p.is_file() and '__pycache__' not in p.parts)

    def _resolve(self, path: str) -> Path | None:
        target = (self.root / path).resolve()
        return target if target.is_relative_to(self.root.resolve()) else None

    def _pytest(self, cwd: Path, args: list[str]) -> ToolResult:
        # COLUMNS largo: o pytest corta a linha do resumo na largura do terminal e some o motivo
        env = {**os.environ, 'PYTHONPATH': str(self.root), 'PYTHONDONTWRITEBYTECODE': '1', 'COLUMNS': '10000'}
        try:
            proc = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-rA', '-p', 'no:cacheprovider', *args],
                                  cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return ToolResult(ok=False, error='Timeout')
        # exit 0 só com testes coletados e aprovados; 5 = nenhum teste coletado
        return ToolResult(ok=proc.returncode == 0, output=proc.stdout,
                          error=proc.stderr if proc.returncode else '', exit_code=proc.returncode)

    def list_files(self) -> ToolResult:
        return ToolResult(ok=True, output='\n'.join(self._paths()))

    def read_file(self, path: str) -> ToolResult:
        target = self._resolve(path)
        if not target or not target.is_file():
            return ToolResult(ok=False, error='Arquivo inexistente ou fora do workspace')
        return ToolResult(ok=True, output=target.read_text())

    def search_code(self, query: str) -> ToolResult:
        hits = [p for p in self._paths() if query in (self.root / p).read_text()]
        return ToolResult(ok=True, output='\n'.join(hits))

    def edit_file(self, path: str, content: str) -> ToolResult:
        target = self._resolve(path)
        if not target:
            return ToolResult(ok=False, error='Caminho fora do workspace')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        return ToolResult(ok=True, output='Arquivo atualizado')

    def run_tests(self, target: str | None = None) -> ToolResult:
        return self._pytest(self.root, [target] if target else [])

    def git_diff(self) -> ToolResult:
        current = {p: (self.root / p).read_text() for p in self._paths()}
        return ToolResult(ok=True, output=''.join(
            make_patch(p, self.original.get(p, ''), c) for p, c in current.items()))

    def apply_patch(self, patch: str) -> ToolResult:
        if not patch.strip():
            return ToolResult(ok=False, error='Patch vazio')
        # git apply fora de repositório recusa caminhos que saem do diretório
        proc = subprocess.run(['git', 'apply', '--whitespace=nowarn', '-'], input=patch, cwd=self.root,
                              capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        return ToolResult(ok=proc.returncode == 0, output=proc.stdout, error=proc.stderr,
                          exit_code=proc.returncode)

    def run_private_tests(self, bundle: PrivateTestBundle, target: str | None = None) -> ToolResult:
        # testes privados ficam fora do workspace editável; o código entra pelo PYTHONPATH
        with tempfile.TemporaryDirectory() as private_dir:
            for f in bundle.files:
                dest = Path(private_dir) / f.path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(f.content)
            return self._pytest(Path(private_dir), [target] if target else [])
