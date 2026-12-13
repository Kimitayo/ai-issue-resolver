
"""Testes de persistência e validação dos snapshots de seleção"""

import json

import pytest

from pydantic import ValidationError

from src.common.schemas import (
    IssueCase,
    Library,
    SelectionResult,
)

from src.common.selection import choose_issue

from src.selection.snapshot import (
    save_selection_snapshot,
    load_selection_snapshot,
    SelectionSnapshot,
)


SHA = "a" * 40


@pytest.fixture
def library():
    """Cria uma biblioteca de teste"""

    return Library(
        repository="psf/requests",
        python_version="3.12",
        test_command=(
            "python",
            "-m",
            "pytest",
            "-q",
            "tests",
        ),
    )


@pytest.fixture
def selection(library):
    """Cria uma seleção válida para os testes"""

    seed = 42
    eligible_ids = (10, 20, 30)

    selected_number = choose_issue(
        eligible_ids,
        seed,
    )

    case = IssueCase(
        case_id=f"psf-requests-issue-{selected_number}",
        repository=library.repository,
        issue_number=selected_number,
        title="Bug de teste",
        description="Descrição do problema para reprodução",
        base_commit=SHA,
        python_version=library.python_version,
        seed=seed,
        selection_reason="Bug simples e reproduzível",
    )

    return SelectionResult(
        status="selected",
        seed=seed,
        eligible_issue_numbers=eligible_ids,
        case=case,
        message="Seleção concluída",
    )


def test_save_creates_snapshot(library, selection, tmp_path):
    """Verifica criação do arquivo JSON"""

    path = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    assert path.exists()
    assert path.suffix == ".json"
    assert path.parent == tmp_path


def test_load_restores_snapshot(library, selection, tmp_path):
    """Verifica recuperação dos dados salvos"""

    path = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    snapshot = load_selection_snapshot(path)

    assert isinstance(snapshot, SelectionSnapshot)
    assert snapshot.library == library
    assert snapshot.selection == selection
    assert snapshot.schema_version == 1


def test_snapshot_preserves_commit(library, selection, tmp_path):
    """Verifica preservação do SHA original"""

    path = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    snapshot = load_selection_snapshot(path)

    assert snapshot.selection.case.base_commit == SHA


def test_snapshot_preserves_test_command(library, selection, tmp_path):
    """Verifica preservação do comando de testes"""

    path = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    snapshot = load_selection_snapshot(path)

    assert snapshot.library.test_command == (
        "python",
        "-m",
        "pytest",
        "-q",
        "tests",
    )


def test_save_same_snapshot_is_idempotent(
    library,
    selection,
    tmp_path,
):
    """Verifica que salvar o mesmo snapshot não gera duplicação"""

    first = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    second = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    assert first == second


def test_save_does_not_overwrite_different_snapshot(
    library,
    selection,
    tmp_path,
):
    """Verifica proteção contra substituição acidental"""

    path = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    path.write_text(
        '{"snapshot": "alterado"}',
        encoding="utf-8",
    )

    with pytest.raises(FileExistsError):
        save_selection_snapshot(
            library,
            selection,
            tmp_path,
        )


def test_rejects_non_selected_result(library):
    """Verifica rejeição de resultados sem issue selecionada"""

    result = SelectionResult(
        status="no_eligible_issue",
        seed=42,
        eligible_issue_numbers=(),
        message="Nenhuma issue elegível",
    )

    with pytest.raises(ValidationError):
        SelectionSnapshot(
            library=library,
            selection=result,
        )


def test_rejects_different_repository(selection):
    """Verifica correspondência entre biblioteca e caso"""

    other_library = Library(
        repository="other/project",
        python_version="3.12",
    )

    with pytest.raises(ValidationError):
        SelectionSnapshot(
            library=other_library,
            selection=selection,
        )


def test_rejects_different_python_version(selection):
    """Verifica correspondência da versão Python"""

    other_library = Library(
        repository="psf/requests",
        python_version="3.11",
    )

    with pytest.raises(ValidationError):
        SelectionSnapshot(
            library=other_library,
            selection=selection,
        )


def test_load_rejects_invalid_json(tmp_path):
    """Verifica tratamento de arquivos JSON inválidos"""

    path = tmp_path / "invalid.json"

    path.write_text(
        "{conteudo inválido",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="JSON inválido"):
        load_selection_snapshot(path)


def test_load_revalidates_snapshot_schema(
    library,
    selection,
    tmp_path,
):
    """Verifica se os dados são validados novamente na leitura"""

    path = save_selection_snapshot(
        library,
        selection,
        tmp_path,
    )

    payload = json.loads(
        path.read_text(encoding="utf-8")
    )

    payload["selection"]["case"]["base_commit"] = "sha-invalido"

    path.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_selection_snapshot(path)
