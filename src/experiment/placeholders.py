"""PLACEHOLDER(integrante 2): ambiente da fixture average, sem Docker nem isolamento.

Implementa EnvironmentManager sobre FakeEvaluationTools (cópia de fixtures/library numa pasta
temporária, pytest de verdade). Serve só para a fixture: qualquer caso recebe o mesmo código.
Trocar pelo EnvironmentManager real de src/environments quando existir.
"""
import shutil
from pathlib import Path
from uuid import uuid4

from src.common.schemas import Architecture, Environment, IssueCase
from tests.evaluation.fake_tools import FakeEvaluationTools


class PublicTools:
    """Fachada só com WorkspaceTools: o resolvedor nunca alcança apply_patch nem run_private_tests."""
    def __init__(self, inner: FakeEvaluationTools):
        self._inner = inner

    def list_files(self):
        return self._inner.list_files()

    def read_file(self, path):
        return self._inner.read_file(path)

    def search_code(self, query):
        return self._inner.search_code(query)

    def edit_file(self, path, content):
        return self._inner.edit_file(path, content)

    def run_tests(self, target=None):
        return self._inner.run_tests(target)

    def git_diff(self):
        return self._inner.git_diff()


class FixtureEnvironmentManager:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._workspaces: dict[str, FakeEvaluationTools] = {}

    def prepare(self, case: IssueCase, architecture: Architecture | str) -> Environment:
        workspace_id = f'{case.case_id}-{architecture}-{uuid4().hex[:8]}'
        self._workspaces[workspace_id] = FakeEvaluationTools(self.root / workspace_id)
        return Environment(workspace_id=workspace_id, case_id=case.case_id, architecture=architecture)

    def tools(self, env: Environment) -> PublicTools:
        return PublicTools(self._workspaces[env.workspace_id])

    def evaluation_tools(self, env: Environment) -> FakeEvaluationTools:
        if env.architecture != 'evaluation':
            raise PermissionError('Ferramentas de avaliação só em workspace de avaliação')
        return self._workspaces[env.workspace_id]

    def cleanup(self, env: Environment) -> None:
        self._workspaces.pop(env.workspace_id, None)
        shutil.rmtree(self.root / env.workspace_id, ignore_errors=True)
