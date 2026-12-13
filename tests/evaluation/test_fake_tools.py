
"""Testes das ferramentas de avaliação em workspace isolado

Verifica execução de testes privados, aplicação de patches,
isolamento dos workspaces e compatibilidade entre sistemas operacionais
"""

import pytest

from src.common.contracts import EvaluationTools
from src.common.schemas import PrivateTestBundle, PrivateTestFile
from tests.evaluation.fake_tools import FakeEvaluationTools, make_patch


ORIGINAL = (
    "def average(values):\n"
    "    return sum(values) / len(values)\n"
)

GOOD = (
    "def average(values):\n"
    "    if not values:\n"
    "        return None\n"
    "    return sum(values) / len(values)\n"
)

ALWAYS_NONE = (
    "def average(values):\n"
    "    return None\n"
)


BUNDLE = PrivateTestBundle(
    case_id="demo-1",
    files=(
        PrivateTestFile(
            path="tests_private/test_average.py",
            content=(
                "from average import average\n\n"
                "def test_empty_input():\n"
                "    assert average([]) is None\n\n"
                "def test_normal_average():\n"
                "    assert average([2, 4, 6]) == 4\n"
            ),
        ),
    ),
)


def normalize_output_paths(output: str) -> str:
    """Normaliza separadores de caminhos para comparação entre sistemas"""

    return output.replace("\\", "/")


@pytest.fixture
def tools(tmp_path):
    return FakeEvaluationTools(tmp_path / "ws")


def test_satisfies_evaluation_tools_protocol(tools):
    """Verifica se as ferramentas respeitam o contrato"""

    tool: EvaluationTools = tools

    assert tool.list_files().output == "average.py"


def test_original_fails_reproduction_for_the_right_reason(tools):
    """Verifica se o código original falha pelo motivo esperado"""

    result = tools.run_private_tests(BUNDLE)

    assert not result.ok

    output = normalize_output_paths(result.output)

    assert (
        "FAILED tests_private/test_average.py::test_empty_input "
        "- ZeroDivisionError"
    ) in output

    assert (
        "PASSED tests_private/test_average.py::test_normal_average"
    ) in output


def test_good_patch_passes(tools):
    """Verifica se a correção adequada passa nos testes"""

    assert tools.apply_patch(
        make_patch("average.py", ORIGINAL, GOOD)
    ).ok

    assert tools.run_private_tests(BUNDLE).ok


def test_always_none_patch_breaks_regression(tools):
    """Verifica se uma correção inadequada é identificada"""

    assert tools.apply_patch(
        make_patch("average.py", ORIGINAL, ALWAYS_NONE)
    ).ok

    result = tools.run_private_tests(BUNDLE)

    output = normalize_output_paths(result.output)

    assert (
        "PASSED tests_private/test_average.py::test_empty_input"
    ) in output

    assert (
        "FAILED tests_private/test_average.py::test_normal_average"
    ) in output


def test_target_runs_a_single_test(tools):
    """Verifica execução direcionada de um único teste"""

    result = tools.run_private_tests(
        BUNDLE,
        "tests_private/test_average.py::test_normal_average",
    )

    assert result.ok
    assert "1 passed" in result.output


@pytest.mark.parametrize(
    "patch",
    [
        "",
        "   ",
        "not a diff",
        make_patch("../outside.py", "", "x = 1\n"),
        make_patch("average.py", "wrong base\n", "x\n"),
    ],
)
def test_rejects_invalid_patches(tools, patch):
    """Verifica se patches inválidos são rejeitados"""

    assert not tools.apply_patch(patch).ok

    assert tools.read_file("average.py").output == ORIGINAL


def test_private_tests_do_not_land_in_workspace(tools):
    """Verifica se testes privados permanecem isolados"""

    tools.run_private_tests(BUNDLE)

    assert tools.list_files().output == "average.py"


def test_workspaces_are_independent(tmp_path):
    """Verifica se alterações em um workspace não afetam outro"""

    a = FakeEvaluationTools(tmp_path / "a")
    b = FakeEvaluationTools(tmp_path / "b")

    a.apply_patch(make_patch("average.py", ORIGINAL, GOOD))

    assert b.read_file("average.py").output == ORIGINAL

    assert "return None" in a.git_diff().output
    assert b.git_diff().output == ""


def test_read_rejects_traversal(tools):
    """Verifica proteção contra acesso fora do workspace"""

    assert not tools.read_file("../secret").ok


def test_summary_line_is_not_truncated_for_long_test_names(tools):
    """Verifica se nomes longos de testes aparecem completos"""

    bundle = PrivateTestBundle(
        case_id="demo-1",
        files=(
            PrivateTestFile(
                path="tests_private/test_issue.py",
                content=(
                    "from average import average\n\n"
                    "def test_average_of_an_empty_list_returns_none_instead_of_raising():\n"
                    "    assert average([]) is None\n"
                ),
            ),
        ),
    )

    output = tools.run_private_tests(bundle).output

    assert "raising - ZeroDivisionError: division by zero" in output
