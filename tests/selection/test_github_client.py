
"""Testes do cliente da API do GitHub"""

import io
import json

import pytest

from urllib.error import HTTPError

from src.selection.catalog import REQUESTS_LIBRARY
from src.selection.github_client import (
    GitHubAPIError,
    GitHubClient,
)


SHA = "a" * 40


class FakeResponse:
    """Simula uma resposta HTTP"""

    def __init__(self, payload):
        self.body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def make_opener(responses, calls=None):
    """Cria um cliente HTTP falso com respostas controladas"""

    if calls is None:
        calls = []

    def opener(request, timeout):
        calls.append({
            "url": request.full_url,
            "timeout": timeout,
            "authorization": request.get_header("Authorization"),
        })

        response = responses.pop(0)

        if isinstance(response, Exception):
            raise response

        return FakeResponse(response)

    return opener


def test_list_open_issues_excludes_pull_requests():
    """Verifica paginação e exclusão de pull requests"""

    calls = []

    responses = [
        [
            {"number": 10, "title": "Bug A"},
            {
                "number": 11,
                "title": "Pull request",
                "pull_request": {"url": "example"},
            },
        ],
        [
            {"number": 12, "title": "Bug B"},
        ],
    ]

    client = GitHubClient(
        opener=make_opener(responses, calls),
    )

    issues = client.list_open_issues(
        REQUESTS_LIBRARY,
        per_page=2,
    )

    assert [issue["number"] for issue in issues] == [10, 12]
    assert len(calls) == 2
    assert "page=1" in calls[0]["url"]
    assert "page=2" in calls[1]["url"]


def test_get_issue():
    """Verifica consulta individual de uma issue"""

    expected = {
        "number": 123,
        "title": "Example bug",
        "body": "Description",
    }

    client = GitHubClient(
        opener=make_opener([expected]),
    )

    result = client.get_issue(
        REQUESTS_LIBRARY,
        123,
    )

    assert result == expected


def test_get_issue_rejects_pull_request():
    """Verifica se pull requests são rejeitados"""

    payload = {
        "number": 123,
        "pull_request": {"url": "example"},
    }

    client = GitHubClient(
        opener=make_opener([payload]),
    )

    with pytest.raises(GitHubAPIError, match="pull request"):
        client.get_issue(REQUESTS_LIBRARY, 123)


def test_get_commit_sha():
    """Verifica resolução do SHA completo"""

    client = GitHubClient(
        opener=make_opener([{"sha": SHA}]),
    )

    result = client.get_commit_sha(
        REQUESTS_LIBRARY,
        "v2.32.3",
    )

    assert result == SHA


def test_invalid_commit_sha():
    """Verifica rejeição de SHA inválido"""

    client = GitHubClient(
        opener=make_opener([{"sha": "12345"}]),
    )

    with pytest.raises(GitHubAPIError, match="40 caracteres"):
        client.get_commit_sha(REQUESTS_LIBRARY, "main")


def test_invalid_repository():
    """Verifica validação do formato do repositório"""

    library = REQUESTS_LIBRARY.model_copy(
        update={"repository": "repositorio-invalido"}
    )

    client = GitHubClient(
        opener=make_opener([]),
    )

    with pytest.raises(ValueError, match="owner/repository"):
        client.list_open_issues(library)


def test_invalid_per_page():
    """Verifica limite de paginação da API"""

    client = GitHubClient(
        opener=make_opener([]),
    )

    with pytest.raises(ValueError):
        client.list_open_issues(
            REQUESTS_LIBRARY,
            per_page=101,
        )


def test_github_http_error():
    """Verifica tratamento de erros HTTP"""

    error = HTTPError(
        url="https://api.github.com/repos/psf/requests/issues",
        code=404,
        msg="Not Found",
        hdrs=None,
        fp=io.BytesIO(b'{"message": "Not Found"}'),
    )

    client = GitHubClient(
        opener=make_opener([error]),
    )

    with pytest.raises(GitHubAPIError) as exc:
        client.get_issue(REQUESTS_LIBRARY, 999999)

    assert exc.value.status_code == 404


def test_invalid_json_response():
    """Verifica tratamento de JSON inválido"""

    class InvalidResponse(FakeResponse):
        def __init__(self):
            self.body = b"invalid json"

    client = GitHubClient(
        opener=lambda request, timeout: InvalidResponse(),
    )

    with pytest.raises(GitHubAPIError, match="JSON inválida"):
        client.get_issue(REQUESTS_LIBRARY, 123)


def test_github_token_is_sent():
    """Verifica envio do token de autenticação"""

    calls = []

    client = GitHubClient(
        token="test-token",
        opener=make_opener(
            [{"number": 123, "title": "Bug"}],
            calls,
        ),
    )

    client.get_issue(REQUESTS_LIBRARY, 123)

    assert calls[0]["authorization"] == "Bearer test-token"
