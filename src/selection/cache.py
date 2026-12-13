
"""
Cache persistente das classificações de issues.

Responsabilidades:
- Salvar classificações concluídas pelo Gemini em arquivos JSON.
- Recuperar classificações sem realizar novas chamadas ao modelo.
- Identificar alterações no conteúdo das issues.
- Separar resultados por repositório e modelo utilizado.
- Evitar arquivos incompletos usando gravação atômica.

O cache fica em results/classification_cache/.
"""

import json
import os
import re

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import ValidationError

from src.common.schemas import Library
from src.selection.policy import IssueAssessment


class ClassificationCacheError(RuntimeError):
    """Representa falhas na leitura ou gravação do cache."""


class ClassificationCache:
    """Gerencia o armazenamento persistente das classificações."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        cache_dir: str | Path = Path("results") / "classification_cache",
    ):
        self.cache_dir = Path(cache_dir)

    @staticmethod
    def _slug(value: str) -> str:
        """Transforma um identificador em nome seguro de diretório."""

        slug = re.sub(
            r"[^A-Za-z0-9_-]+",
            "-",
            value,
        ).strip("-_")

        return slug or "unknown"

    def _cache_path(
        self,
        issue_number: int,
        library: Library,
        model_name: str,
    ) -> Path:
        """Monta o caminho do arquivo correspondente à classificação."""

        repository = library.repository

        repository_slug = self._slug(
            repository.replace("/", "-")
        )

        model_slug = self._slug(model_name)

        model_hash = sha256(
            model_name.encode("utf-8")
        ).hexdigest()[:10]

        directory = (
            self.cache_dir
            / repository_slug
            / f"{model_slug}-{model_hash}"
        )

        return directory / f"{issue_number}.json"

    @staticmethod
    def _extract_labels(issue: dict) -> list[str]:
        """Normaliza as labels da issue."""

        labels = []

        for label in issue.get("labels", []):
            if isinstance(label, dict):
                name = label.get("name", "")
            elif isinstance(label, str):
                name = label
            else:
                continue

            if name:
                labels.append(name)

        return sorted(labels)

    def _fingerprint(
        self,
        issue: dict,
        library: Library,
        model_name: str,
    ) -> str:
        """
        Calcula uma identificação do conteúdo analisado.

        Se o título, descrição, labels ou modelo mudar,
        o resultado antigo não será reutilizado.
        """

        payload = {
            "repository": library.repository,
            "issue_number": issue["number"],
            "state": issue.get("state"),
            "title": issue.get("title"),
            "body": issue.get("body"),
            "labels": self._extract_labels(issue),
            "model": model_name,
        }

        serialized = json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )

        return sha256(
            serialized.encode("utf-8")
        ).hexdigest()

    def get(
        self,
        issue: dict,
        library: Library,
        model_name: str,
    ) -> IssueAssessment | None:
        """
        Recupera uma classificação existente.

        Retorna:
            IssueAssessment: classificação encontrada e válida.
            None: cache inexistente ou conteúdo desatualizado.
        """

        path = self._cache_path(
            issue["number"],
            library,
            model_name,
        )

        if not path.exists():
            return None

        try:
            data = json.loads(
                path.read_text(encoding="utf-8")
            )

        except (OSError, json.JSONDecodeError) as exc:
            raise ClassificationCacheError(
                f"Não foi possível ler o cache: {path}"
            ) from exc

        if not isinstance(data, dict):
            return None

        if data.get("schema_version") != self.SCHEMA_VERSION:
            return None

        if data.get("repository") != library.repository:
            return None

        if data.get("model") != model_name:
            return None

        if data.get("issue_number") != issue["number"]:
            return None

        current_fingerprint = self._fingerprint(
            issue,
            library,
            model_name,
        )

        if data.get("fingerprint") != current_fingerprint:
            return None

        try:
            return IssueAssessment.model_validate(
                data["assessment"]
            )

        except (ValidationError, KeyError, TypeError):
            return None

    def set(
        self,
        issue: dict,
        library: Library,
        model_name: str,
        assessment: IssueAssessment,
    ) -> Path:
        """
        Persiste uma classificação concluída.

        A gravação é atômica para evitar arquivos incompletos
        caso a aplicação seja interrompida durante a operação.
        """

        path = self._cache_path(
            issue["number"],
            library,
            model_name,
        )

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        data = {
            "schema_version": self.SCHEMA_VERSION,
            "repository": library.repository,
            "issue_number": issue["number"],
            "model": model_name,
            "fingerprint": self._fingerprint(
                issue,
                library,
                model_name,
            ),
            "cached_at_utc": datetime.now(
                timezone.utc
            ).isoformat(),
            "assessment": assessment.model_dump(
                mode="json"
            ),
        }

        temporary_path = None

        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                json.dump(
                    data,
                    temporary_file,
                    ensure_ascii=False,
                    indent=2,
                )

                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            os.replace(
                temporary_path,
                path,
            )

        except OSError as exc:

            if temporary_path and temporary_path.exists():
                temporary_path.unlink(missing_ok=True)

            raise ClassificationCacheError(
                f"Não foi possível salvar a classificação "
                f"da issue #{issue['number']}: {exc}"
            ) from exc

        return path
