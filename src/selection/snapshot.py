
"""Persistência e validação dos snapshots de seleção de issues"""

import json
import os
import re
import tempfile

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from src.common.schemas import Library, SelectionResult


DEFAULT_SNAPSHOT_DIR = Path("results") / "selections"


class SelectionSnapshot(BaseModel):
    """Representa um snapshot completo e imutável de seleção"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    library: Library
    selection: SelectionResult

    @model_validator(mode="after")
    def validate_snapshot(self):
        """Verifica a consistência dos dados congelados"""

        if self.selection.status != "selected":
            raise ValueError(
                "Somente seleções concluídas podem ser persistidas"
            )

        case = self.selection.case

        if case is None:
            raise ValueError("O snapshot precisa conter um caso")

        if case.repository != self.library.repository:
            raise ValueError(
                "O repositório do caso não corresponde à biblioteca"
            )

        if case.python_version != self.library.python_version:
            raise ValueError(
                "A versão Python do caso não corresponde à biblioteca"
            )

        if case.seed != self.selection.seed:
            raise ValueError(
                "A seed do caso não corresponde à seleção"
            )

        if case.issue_number not in self.selection.eligible_issue_numbers:
            raise ValueError(
                "A issue selecionada não está na lista de elegíveis"
            )

        return self


def _snapshot_filename(snapshot: SelectionSnapshot) -> str:
    """Gera um nome seguro e previsível para o snapshot"""

    case = snapshot.selection.case

    safe_case_id = re.sub(
        r"[^A-Za-z0-9_-]+",
        "-",
        case.case_id,
    ).strip("-_")

    if not safe_case_id:
        raise ValueError("Identificador do caso inválido")

    return (
        f"{safe_case_id}"
        f"-seed-{snapshot.selection.seed}.json"
    )


def save_selection_snapshot(
    library: Library,
    selection: SelectionResult,
    output_dir: str | Path = DEFAULT_SNAPSHOT_DIR,
) -> Path:
    """Valida e salva um snapshot de seleção em JSON"""

    snapshot = SelectionSnapshot(
        library=library,
        selection=selection,
    )

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    destination = directory / _snapshot_filename(snapshot)

    content = json.dumps(
        snapshot.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"

    # Impede a substituição de um snapshot diferente
    if destination.exists():
        existing = destination.read_text(encoding="utf-8")

        if existing == content:
            return destination

        raise FileExistsError(
            f"Já existe um snapshot diferente em {destination}"
        )

    temporary_path = None

    try:
        # Grava primeiro em um arquivo temporário
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:

            temporary_file.write(content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

            temporary_path = Path(temporary_file.name)

        # Verifica novamente antes de publicar o arquivo
        if destination.exists():
            existing = destination.read_text(encoding="utf-8")

            if existing == content:
                return destination

            raise FileExistsError(
                f"Já existe um snapshot diferente em {destination}"
            )

        # Publica o arquivo de forma atômica
        os.replace(temporary_path, destination)
        temporary_path = None

        return destination

    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def load_selection_snapshot(
    path: str | Path,
) -> SelectionSnapshot:
    """Carrega e valida um snapshot existente"""

    snapshot_path = Path(path)

    content = snapshot_path.read_text(encoding="utf-8")

    try:
        payload = json.loads(content)

    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Arquivo JSON inválido: {snapshot_path}"
        ) from exc

    return SelectionSnapshot.model_validate(payload)
