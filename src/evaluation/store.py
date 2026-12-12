"""Congelamento das rubricas e dos testes privados em private_eval/.

Um caso é gravado uma única vez (sem sobrescrever) e relido sempre com conferência de
hash: o do bundle vem do contrato (RubricSet.private_test_sha256) e o da rubrica fica no
manifesto, para detectar peso ou critério alterado depois da geração.

O manifesto também guarda o que o contrato Rubric não comporta (extra='forbid'):
- criterion_tests: criterion_id -> testes pytest que o verificam;
- reproduction_tests: testes que falharam no original pelo motivo da issue (fail-to-pass);
- public_baseline: testes públicos da biblioteca que passavam no original (pass-to-pass).
"""
import json
import os
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from src.common.schemas import PrivateTestBundle, RubricSet

DEFAULT_ROOT = Path('private_eval')


class IntegrityError(Exception):
    """Artefato congelado ausente, inconsistente ou alterado."""


class Manifest(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    case_id: str
    rubric_id: str
    rubric_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    private_test_bundle_id: str
    private_test_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    criterion_tests: dict[str, tuple[str, ...]]
    reproduction_tests: tuple[str, ...] = Field(min_length=1)
    public_baseline: tuple[str, ...] = ()


class FrozenCase(BaseModel):
    model_config = ConfigDict(frozen=True)
    rubrics: RubricSet
    bundle: PrivateTestBundle
    manifest: Manifest


def rubric_digest(rubrics: RubricSet) -> str:
    payload = json.dumps(rubrics.model_dump(mode='json'), sort_keys=True,
                         ensure_ascii=False, separators=(',', ':'))
    return sha256(payload.encode('utf-8')).hexdigest()


def check_consistency(rubrics: RubricSet, bundle: PrivateTestBundle,
                      criterion_tests: dict[str, tuple[str, ...]],
                      reproduction_tests: tuple[str, ...]) -> None:
    if bundle.case_id != rubrics.case_id:
        raise IntegrityError('Bundle e rubrica de casos diferentes')
    if bundle.digest() != rubrics.private_test_sha256:
        raise IntegrityError('Hash do bundle não confere com a rubrica')
    test_ids = {c.criterion_id for c in rubrics.criteria if c.verification == 'test'}
    if set(criterion_tests) != test_ids:
        raise IntegrityError('Todo critério de teste, e só ele, precisa de testes mapeados')
    files = {f.path for f in bundle.files}
    for criterion_id, node_ids in criterion_tests.items():
        if not node_ids:
            raise IntegrityError(f'Critério {criterion_id} sem teste')
        for node_id in node_ids:
            if node_id.split('::', 1)[0] not in files or '::' not in node_id:
                raise IntegrityError(f'Teste {node_id} não existe no bundle')
    mapped = {n for nodes in criterion_tests.values() for n in nodes}
    if not reproduction_tests or not set(reproduction_tests) <= mapped:
        raise IntegrityError('Testes de reprodução precisam estar entre os testes mapeados')


class ArtifactStore:
    def __init__(self, root: Path = DEFAULT_ROOT):
        self.root = Path(root)

    def _dir(self, case_id: str) -> Path:
        if not case_id or '/' in case_id or '\\' in case_id or case_id.startswith('.'):
            raise IntegrityError('case_id inválido para caminho')
        return self.root / case_id

    def freeze(self, rubrics: RubricSet, bundle: PrivateTestBundle,
               criterion_tests: dict[str, tuple[str, ...]], reproduction_tests: tuple[str, ...],
               public_baseline: tuple[str, ...] = ()) -> Manifest:
        check_consistency(rubrics, bundle, criterion_tests, reproduction_tests)
        manifest = Manifest(case_id=rubrics.case_id, rubric_id=rubrics.rubric_id,
                            rubric_sha256=rubric_digest(rubrics),
                            private_test_bundle_id=rubrics.private_test_bundle_id,
                            private_test_sha256=rubrics.private_test_sha256,
                            criterion_tests=criterion_tests,
                            reproduction_tests=reproduction_tests, public_baseline=public_baseline)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        case_dir = self._dir(rubrics.case_id)
        try:
            case_dir.mkdir(mode=0o700)  # falha se já existe: congelado não se sobrescreve
        except FileExistsError:
            raise IntegrityError(f'Caso {rubrics.case_id} já congelado') from None
        for name, model in (('rubrics', rubrics), ('bundle', bundle), ('manifest', manifest)):
            path = case_dir / f'{name}.json'
            path.write_text(model.model_dump_json(indent=2), encoding='utf-8')
            os.chmod(path, 0o400)
        return manifest

    def record_generation(self, case_id: str, report_json: str) -> None:
        """Relatório da geração (tentativas, motivos). Privado: os motivos citam nomes de testes."""
        self._dir(case_id)
        reports = self.root / '_generations'
        reports.mkdir(mode=0o700, parents=True, exist_ok=True)
        (reports / f'{case_id}.json').write_text(report_json, encoding='utf-8')

    def generation_reports(self) -> list[str]:
        reports = self.root / '_generations'
        return [p.read_text('utf-8') for p in sorted(reports.glob('*.json'))] if reports.exists() else []

    def load(self, case_id: str) -> FrozenCase:
        case_dir = self._dir(case_id)
        try:
            rubrics = RubricSet.model_validate_json((case_dir / 'rubrics.json').read_text('utf-8'))
            bundle = PrivateTestBundle.model_validate_json((case_dir / 'bundle.json').read_text('utf-8'))
            manifest = Manifest.model_validate_json((case_dir / 'manifest.json').read_text('utf-8'))
        except (OSError, ValueError) as exc:
            raise IntegrityError(f'Artefatos de {case_id} ausentes ou corrompidos: {exc}') from exc
        if rubric_digest(rubrics) != manifest.rubric_sha256:
            raise IntegrityError('Rubrica alterada depois do congelamento')
        if (manifest.case_id, manifest.rubric_id, manifest.private_test_sha256) != (
                case_id, rubrics.rubric_id, rubrics.private_test_sha256):
            raise IntegrityError('Manifesto não corresponde à rubrica')
        check_consistency(rubrics, bundle, manifest.criterion_tests, manifest.reproduction_tests)
        return FrozenCase(rubrics=rubrics, bundle=bundle, manifest=manifest)
