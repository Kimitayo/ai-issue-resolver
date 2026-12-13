
"""Cliente da API REST do GitHub para consulta de issues e commits"""

import json
import os
import re

from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from src.common.schemas import Library


GITHUB_API_URL = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
DEFAULT_TIMEOUT = 20
DEFAULT_PER_PAGE = 100

REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")

COMMIT_SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$")


class GitHubAPIError(RuntimeError):
    """Representa falhas de comunicação ou respostas inválidas da API"""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code


class GitHubClient:
    """Realiza consultas públicas e autenticadas à API do GitHub"""

    def __init__(
        self,
        token: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        base_url: str = GITHUB_API_URL,
        opener: Callable | None = None,
    ):
        if timeout <= 0:
            raise ValueError("O timeout deve ser positivo")

        self.token = token or os.getenv("GITHUB_TOKEN")
        self.timeout = timeout
        self.base_url = base_url.rstrip("/")
        self.opener = opener or urlopen

    @staticmethod
    def _repository_path(repository: str) -> str:
        """Valida e prepara o caminho de um repositório"""

        parts = repository.split("/")

        if len(parts) != 2:
            raise ValueError(
                "O repositório deve utilizar o formato owner/repository"
            )

        owner, name = parts

        for part in parts:
            if (
                not REPOSITORY_PATTERN.fullmatch(part)
                or part in {".", ".."}
            ):
                raise ValueError("Identificador de repositório inválido")

        return (
            f"/repos/{quote(owner, safe='')}"
            f"/{quote(name, safe='')}"
        )

    @staticmethod
    def _error_message(body: bytes) -> str:
        """Extrai a mensagem de erro retornada pelo GitHub"""

        try:
            payload = json.loads(body.decode("utf-8"))

            if isinstance(payload, dict):
                return str(payload.get("message", "Erro desconhecido"))

        except (UnicodeDecodeError, json.JSONDecodeError):
            pass

        return body.decode("utf-8", errors="replace")[:500]

    def _request_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """Executa uma requisição GET e interpreta a resposta JSON"""

        url = f"{self.base_url}{path}"

        if params:
            url = f"{url}?{urlencode(params)}"

        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
            "User-Agent": "ai-issue-resolver",
        }

        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        request = Request(
            url,
            headers=headers,
            method="GET",
        )

        try:
            response = self.opener(
                request,
                timeout=self.timeout,
            )

            with response:
                body = response.read()

        except HTTPError as exc:
            message = self._error_message(exc.read())

            raise GitHubAPIError(
                f"GitHub retornou HTTP {exc.code}: {message}",
                status_code=exc.code,
            ) from exc

        except (URLError, TimeoutError, OSError) as exc:
            raise GitHubAPIError(
                f"Falha de comunicação com o GitHub: {exc}"
            ) from exc

        try:
            return json.loads(body.decode("utf-8"))

        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GitHubAPIError(
                "A API do GitHub retornou uma resposta JSON inválida"
            ) from exc

    def list_open_issues(
        self,
        library: Library,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> list[dict[str, Any]]:
        """Lista issues abertas e remove pull requests dos resultados"""

        if not 1 <= per_page <= 100:
            raise ValueError("per_page deve estar entre 1 e 100")

        repository_path = self._repository_path(
            library.repository
        )

        issues = []
        page = 1

        while True:
            payload = self._request_json(
                f"{repository_path}/issues",
                params={
                    "state": "open",
                    "per_page": per_page,
                    "page": page,
                    "sort": "created",
                    "direction": "desc",
                },
            )

            if not isinstance(payload, list):
                raise GitHubAPIError(
                    "A API não retornou uma lista de issues"
                )

            for issue in payload:
                if not isinstance(issue, dict):
                    raise GitHubAPIError(
                        "A API retornou uma issue inválida"
                    )

                # O endpoint de issues também retorna pull requests
                if "pull_request" not in issue:
                    issues.append(issue)

            if len(payload) < per_page:
                break

            page += 1

        return issues

    def get_issue(
        self,
        library: Library,
        issue_number: int,
    ) -> dict[str, Any]:
        """Consulta os detalhes de uma issue específica"""

        if (
            not isinstance(issue_number, int)
            or isinstance(issue_number, bool)
            or issue_number <= 0
        ):
            raise ValueError("Número de issue inválido")

        repository_path = self._repository_path(
            library.repository
        )

        payload = self._request_json(
            f"{repository_path}/issues/{issue_number}"
        )

        if not isinstance(payload, dict):
            raise GitHubAPIError(
                "A API não retornou os detalhes da issue"
            )

        if "pull_request" in payload:
            raise GitHubAPIError(
                "O identificador informado corresponde a um pull request"
            )

        return payload

    def get_commit_sha(
        self,
        library: Library,
        ref: str,
    ) -> str:
        """Resolve uma referência Git para o SHA completo do commit"""

        if not ref or not ref.strip():
            raise ValueError("A referência do commit não pode ser vazia")

        repository_path = self._repository_path(
            library.repository
        )

        payload = self._request_json(
            f"{repository_path}/commits/{quote(ref, safe='')}"
        )

        if not isinstance(payload, dict):
            raise GitHubAPIError(
                "A API não retornou os dados do commit"
            )

        sha = payload.get("sha")

        if not isinstance(sha, str):
            raise GitHubAPIError(
                "A resposta não contém o SHA do commit"
            )

        if not COMMIT_SHA_PATTERN.fullmatch(sha):
            raise GitHubAPIError(
                "O SHA retornado não possui 40 caracteres hexadecimais"
            )

        return sha.lower()
