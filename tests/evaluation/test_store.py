import os
import stat

import pytest

from src.common.schemas import PrivateTestBundle, PrivateTestFile, Rubric, RubricSet
from src.evaluation.store import ArtifactStore, IntegrityError

TEST_FILE = 'tests_private/test_average.py'
BUNDLE = PrivateTestBundle(case_id='demo-1', files=(PrivateTestFile(
    path=TEST_FILE,
    content='from average import average\n\n'
            'def test_empty_input():\n    assert average([]) is None\n\n'
            'def test_normal_average():\n    assert average([2, 4, 6]) == 4\n'),))
CRITERIA = (
    Rubric(criterion_id='empty_input', description='Empty list', weight=50,
           acceptance='average([]) is None', verification='test', mandatory=True),
    Rubric(criterion_id='normal_input', description='Keep mean', weight=35,
           acceptance='average([2,4,6]) == 4', verification='test', mandatory=True),
    Rubric(criterion_id='diagnosis', description='Diagnosis', weight=15,
           acceptance='Explains division by zero', verification='judge', mandatory=False),
)
RUBRICS = RubricSet(case_id='demo-1', rubric_id='rubric-demo-1', criteria=CRITERIA,
                    private_test_bundle_id='tests-demo-1', private_test_sha256=BUNDLE.digest())
TESTS = {'empty_input': (f'{TEST_FILE}::test_empty_input',),
         'normal_input': (f'{TEST_FILE}::test_normal_average',)}
REPRO = (f'{TEST_FILE}::test_empty_input',)


@pytest.fixture
def store(tmp_path):
    return ArtifactStore(tmp_path / 'private_eval')


def test_freeze_and_load_roundtrip(store):
    manifest = store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    frozen = store.load('demo-1')
    assert frozen.rubrics == RUBRICS and frozen.bundle == BUNDLE and frozen.manifest == manifest
    assert frozen.manifest.criterion_tests == TESTS
    assert frozen.manifest.reproduction_tests == REPRO


@pytest.mark.parametrize('repro', [(), (f'{TEST_FILE}::test_unmapped',)])
def test_rejects_reproduction_tests_outside_map(store, repro):
    with pytest.raises(IntegrityError, match='reprodução'):
        store.freeze(RUBRICS, BUNDLE, TESTS, repro)



def test_files_are_private_and_read_only(store):
    """Verifica as permissões respeitando as diferenças entre sistemas."""

    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)

    case_dir = store.root / "demo-1"

    if os.name == "nt":
        # No Windows, chmod em arquivos controla principalmente
        # o atributo somente leitura.
        # Permissões de diretório exigem ACLs próprias.
        assert all(
            not (os.stat(path).st_mode & stat.S_IWRITE)
            for path in case_dir.iterdir()
        )

    else:
        # No Linux e macOS, verificamos os modos POSIX.
        assert stat.S_IMODE(os.stat(case_dir).st_mode) == 0o700

        assert all(
            stat.S_IMODE(os.stat(path).st_mode) == 0o400
            for path in case_dir.iterdir()
        )



def test_cannot_freeze_twice(store):
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    with pytest.raises(IntegrityError, match='já congelado'):
        store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)


def test_rejects_bundle_hash_mismatch(store):
    other = RUBRICS.model_copy(update={'private_test_sha256': 'f' * 64})
    with pytest.raises(IntegrityError, match='Hash'):
        store.freeze(other, BUNDLE, TESTS, REPRO)


def test_rejects_bundle_from_other_case(store):
    other = PrivateTestBundle(case_id='demo-2', files=BUNDLE.files)
    with pytest.raises(IntegrityError, match='casos diferentes'):
        store.freeze(RUBRICS.model_copy(update={'private_test_sha256': other.digest()}), other, TESTS, REPRO)


@pytest.mark.parametrize('tests', [
    {'empty_input': TESTS['empty_input']},                                   # critério de teste sem mapa
    {**TESTS, 'diagnosis': (f'{TEST_FILE}::test_empty_input',)},             # critério judge mapeado
    {**TESTS, 'normal_input': ()},                                           # lista vazia
    {**TESTS, 'normal_input': ('tests_private/missing.py::test_x',)},        # arquivo fora do bundle
    {**TESTS, 'normal_input': (TEST_FILE,)},                                 # sem ::teste
])
def test_rejects_bad_criterion_test_map(store, tests):
    with pytest.raises(IntegrityError):
        store.freeze(RUBRICS, BUNDLE, tests, REPRO)
    assert not (store.root / 'demo-1').exists()


def _tamper(store, name, old, new):
    path = store.root / 'demo-1' / f'{name}.json'
    os.chmod(path, 0o600)
    path.write_text(path.read_text().replace(old, new, 1))


def test_detects_tampered_rubric_weight(store):
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    _tamper(store, 'rubrics', '"weight": 50', '"weight": 40')
    _tamper(store, 'rubrics', '"weight": 35', '"weight": 45')
    with pytest.raises(IntegrityError, match='Rubrica alterada'):
        store.load('demo-1')


def test_detects_tampered_private_test(store):
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    _tamper(store, 'bundle', 'is None', 'is not None')
    with pytest.raises(IntegrityError, match='Hash'):
        store.load('demo-1')


def test_missing_or_corrupted_case(store):
    with pytest.raises(IntegrityError, match='ausentes'):
        store.load('demo-1')
    store.freeze(RUBRICS, BUNDLE, TESTS, REPRO)
    _tamper(store, 'manifest', '{', '[')
    with pytest.raises(IntegrityError, match='corrompidos'):
        store.load('demo-1')


@pytest.mark.parametrize('case_id', ['', '../x', 'a/b', '.hidden'])
def test_rejects_case_id_used_as_path(store, case_id):
    with pytest.raises(IntegrityError, match='case_id'):
        store.load(case_id)
