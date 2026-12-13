"""Testes do adaptador de sandbox para src/common/contracts.py."""
from __future__ import annotations

import inspect
import subprocess
from pathlib import Path
from typing import Protocol

import pytest

from src.common import contracts
from src.common.schemas import IssueCase, PrivateTestBundle, PrivateTestFile
from src.environments.adapter import (
    SandboxEnvironmentManager,
    SandboxEvaluationTools,
    SandboxWorkspaceTools,
)
from src.environments.backends import is_docker_available
from src.evaluation.report import parse_report


def _init_src_layout_repo(repo_dir: Path) -> str:
    """Cria um repositório Git mínimo com layout src/ e retorna o SHA do commit."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "src" / "pkg").mkdir(parents=True)
    (repo_dir / "tests").mkdir(parents=True)

    (repo_dir / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo_dir / "src" / "pkg" / "math_ops.py").write_text(
        "def mean(values: list[float]) -> float:\n"
        "    return sum(values) / len(values)\n",
        encoding="utf-8",
    )
    (repo_dir / "tests" / "test_math_ops.py").write_text(
        "from pkg.math_ops import mean\n\n"
        "def test_mean_non_empty() -> None:\n"
        "    assert mean([2, 4]) == 3\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return sha


def _make_case(commit: str) -> IssueCase:
    return IssueCase(
        case_id="demo-mean-empty",
        repository="demo/pkg",
        issue_number=1,
        title="mean([]) lança ZeroDivisionError",
        description="mean([]) deve lançar ValueError",
        base_commit=commit,
        python_version="3.12",
        seed=42,
        selection_reason="teste unitário",
    )


def test_adapter_matches_shared_contracts() -> None:
    pairs = [
        (contracts.EnvironmentManager, SandboxEnvironmentManager),
        (contracts.WorkspaceTools, SandboxWorkspaceTools),
        (contracts.EvaluationTools, SandboxEvaluationTools),
    ]
    for proto, impl in pairs:
        assert Protocol not in impl.__mro__
        assert proto not in impl.__mro__
        members = {
            name: fn
            for name, fn in inspect.getmembers(proto, predicate=inspect.isfunction)
            if not name.startswith("_")
        }
        for name, proto_fn in members.items():
            assert hasattr(impl, name), f"{impl.__name__} não implementa {name}"
            proto_params = list(inspect.signature(proto_fn).parameters.keys())
            impl_params = list(inspect.signature(getattr(impl, name)).parameters.keys())
            assert impl_params == proto_params, f"{impl.__name__}.{name}: {impl_params} != {proto_params}"


def test_local_sandbox_lifecycle_isolation_and_private_tests(tmp_path: Path) -> None:
    repo = tmp_path / "origin_repo"
    commit = _init_src_layout_repo(repo)
    case = _make_case(commit)

    manager = SandboxEnvironmentManager(
        backend="local",
        base_temp_dir=tmp_path / "sandboxes",
        local_repos={"demo/pkg": repo},
    )

    env_wf = manager.prepare(case, "workflow")
    env_sa = manager.prepare(case, "single_agent")
    try:
        # Resolver não pode obter ferramentas de avaliação
        with pytest.raises(PermissionError):
            manager.evaluation_tools(env_wf)

        tools_wf = manager.tools(env_wf)
        tools_sa = manager.tools(env_sa)
        assert not hasattr(tools_wf, "apply_patch")
        assert not hasattr(tools_wf, "run_private_tests")

        listed = tools_wf.list_files()
        assert listed.ok
        assert "src/pkg/math_ops.py" in listed.output

        found = tools_wf.search_code("def mean")
        assert found.ok
        assert found.output.splitlines() == ["src/pkg/math_ops.py"]

        # Edição em workflow não afeta single_agent
        fixed = (
            "def mean(values: list[float]) -> float:\n"
            "    if not values:\n"
            "        raise ValueError('empty')\n"
            "    return sum(values) / len(values)\n"
        )
        edited = tools_wf.edit_file("src/pkg/math_ops.py", fixed)
        assert edited.ok
        assert "ValueError" not in tools_sa.read_file("src/pkg/math_ops.py").output

        public = tools_wf.run_tests()
        assert public.ok
        assert public.exit_code == 0
        parsed_pub = parse_report(public.output)
        assert parsed_pub["tests/test_math_ops.py::test_mean_non_empty"][0] == "PASSED"

        diff = tools_wf.git_diff()
        assert diff.ok
        assert "raise ValueError('empty')" in diff.output
        patch = diff.output
    finally:
        manager.cleanup(env_wf)
        manager.cleanup(env_sa)

    # Avaliação em workspace limpo com testes privados fora do workspace
    bundle = PrivateTestBundle(
        case_id=case.case_id,
        files=(
            PrivateTestFile(
                path="test_repro.py",
                content=(
                    "import pytest\n"
                    "from pkg.math_ops import mean\n\n"
                    "def test_empty_raises_value_error() -> None:\n"
                    "    with pytest.raises(ValueError):\n"
                    "        mean([])\n"
                ),
            ),
        ),
    )

    env_eval = manager.prepare(case, "evaluation")
    try:
        ev_tools = manager.evaluation_tools(env_eval)

        # Antes do patch, reprodução falha com ZeroDivisionError preservado na saída
        before = ev_tools.run_private_tests(bundle)
        assert not before.ok
        assert before.exit_code == 1
        before_report = parse_report(before.output)
        status, reason = before_report["test_repro.py::test_empty_raises_value_error"]
        assert status == "FAILED"
        assert "ZeroDivisionError" in reason

        # Bloqueio de patch malicioso (path traversal)
        bad_patch = "--- a/../escape.py\n+++ b/../escape.py\n@@ -0,0 +1 @@\n+x = 1\n"
        blocked = ev_tools.apply_patch(bad_patch)
        assert not blocked.ok

        # Aplica o patch válido e reexecuta os testes privados
        applied = ev_tools.apply_patch(patch)
        assert applied.ok

        after = ev_tools.run_private_tests(bundle)
        assert after.ok
        assert after.exit_code == 0
        after_report = parse_report(after.output)
        assert after_report["test_repro.py::test_empty_raises_value_error"][0] == "PASSED"
    finally:
        manager.cleanup(env_eval)


def test_workspace_tools_blocks_unsafe_targets_and_paths(tmp_path: Path) -> None:
    repo = tmp_path / "origin_repo"
    commit = _init_src_layout_repo(repo)
    case = _make_case(commit)

    manager = SandboxEnvironmentManager(
        backend="local",
        base_temp_dir=tmp_path / "sandboxes",
        local_repos={"demo/pkg": repo},
    )
    env = manager.prepare(case, "workflow")
    try:
        tools = manager.tools(env)
        assert not tools.read_file("../outside.txt").ok
        assert not tools.edit_file(".env", "SECRET=1").ok
        assert not tools.run_tests("../escape").ok
        assert not tools.run_tests("tests; rm -rf /").ok
        assert not tools.run_tests("/etc/passwd").ok
    finally:
        manager.cleanup(env)


@pytest.mark.skipif(not is_docker_available(), reason="Docker daemon não disponível")
def test_docker_sandbox_adapter_end_to_end(tmp_path: Path) -> None:
    repo = tmp_path / "origin_repo"
    commit = _init_src_layout_repo(repo)
    case = _make_case(commit)

    manager = SandboxEnvironmentManager(
        backend="docker",
        base_temp_dir=tmp_path / "sandboxes",
        local_repos={"demo/pkg": repo},
    )

    bundle = PrivateTestBundle(
        case_id=case.case_id,
        files=(
            PrivateTestFile(
                path="test_repro.py",
                content=(
                    "import pytest\n"
                    "from pkg.math_ops import mean\n\n"
                    "def test_empty_raises_value_error() -> None:\n"
                    "    with pytest.raises(ValueError):\n"
                    "        mean([])\n"
                ),
            ),
        ),
    )

    env_eval = manager.prepare(case, "evaluation")
    try:
        ev = manager.evaluation_tools(env_eval)
        before = ev.run_private_tests(bundle)
        assert not before.ok
        assert before.exit_code == 1
        before_report = parse_report(before.output)
        assert before_report["test_repro.py::test_empty_raises_value_error"][0] == "FAILED"
        assert "ZeroDivisionError" in before_report["test_repro.py::test_empty_raises_value_error"][1]

        fixed = (
            "def mean(values: list[float]) -> float:\n"
            "    if not values:\n"
            "        raise ValueError('empty')\n"
            "    return sum(values) / len(values)\n"
        )
        assert ev.edit_file("src/pkg/math_ops.py", fixed).ok
        after = ev.run_private_tests(bundle)
        assert after.ok
        assert after.exit_code == 0
        after_report = parse_report(after.output)
        assert after_report["test_repro.py::test_empty_raises_value_error"][0] == "PASSED"
    finally:
        manager.cleanup(env_eval)
