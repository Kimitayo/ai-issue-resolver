"""Geração das rubricas e testes privados, validados no código original antes de congelar.

O Proposer é quem escreve critérios e testes (o agente LLM entra depois nesse encaixe;
nos testes, uma proposta fixa). Este módulo não confia na proposta: monta os contratos,
roda os testes no original e só congela se
- cada teste de reprodução FALHA (não erro de coleta) com a falha esperada na mensagem;
- todo outro teste mapeado PASSA (senão testa comportamento inventado);
- o proposer não editou o workspace.
Falhou: devolve o motivo ao proposer como feedback e tenta de novo, até o limite.
Esgotou: InvalidCaseError com os motivos, para o caso sair do benchmark antes das arquiteturas.
"""
import time
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.common.contracts import EvaluationTools
from src.common.schemas import (IssueCase, Metrics, PrivateTestBundle, PrivateTestFile,
                                Rubric, RubricSet)
from src.evaluation.report import parse_report
from src.evaluation.store import ArtifactStore, IntegrityError, check_consistency

DEFAULT_MAX_ATTEMPTS = 3
BASELINE_RUNS = 2  # teste público só entra na baseline se passar nas duas (descarta instável)


class Proposal(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    criteria: tuple[Rubric, ...]
    tests: tuple[PrivateTestFile, ...]
    criterion_tests: dict[str, tuple[str, ...]]
    # node id do teste de reprodução -> trecho esperado na falha (ex.: 'ZeroDivisionError')
    reproduction_tests: dict[str, str] = Field(min_length=1)


class Proposer(Protocol):
    def __call__(self, case: IssueCase, tools: EvaluationTools, feedback: str | None) -> Proposal: ...


class GenerationReport(BaseModel):
    model_config = ConfigDict(frozen=True)
    case_id: str
    status: str  # 'frozen' | 'reused' | 'invalid_case'
    attempts: int
    failures: tuple[str, ...] = ()
    public_baseline: tuple[str, ...] = ()
    metrics: Metrics


class InvalidCaseError(Exception):
    def __init__(self, report: GenerationReport):
        super().__init__(f'Caso {report.case_id} inválido: ' + ' | '.join(report.failures))
        self.report = report


class ProposalRejected(Exception):
    """Proposta inválida; a mensagem vira feedback para a próxima tentativa."""



def check_on_original(proposal: Proposal, output: str) -> None:
    report = parse_report(output)
    for node_id in sorted({n for nodes in proposal.criterion_tests.values() for n in nodes}):
        status, message = report.get(node_id, ('MISSING', ''))
        if status == 'MISSING':
            file_status = report.get(node_id.split('::', 1)[0], ('', ''))[0]
            raise ProposalRejected(f'{node_id}: não rodou no original'
                            + (' (erro de coleta/import)' if file_status == 'ERROR' else ''))
        expected = proposal.reproduction_tests.get(node_id)
        if expected is not None:
            if status != 'FAILED':
                raise ProposalRejected(f'{node_id}: deveria falhar no original, mas deu {status}')
            if expected not in message:
                raise ProposalRejected(f'{node_id}: falhou por outro motivo ({message!r}); esperado {expected!r}')
        elif status != 'PASSED':
            raise ProposalRejected(f'{node_id}: teste de preservação deu {status} no original ({message})')


def public_baseline(tools: EvaluationTools) -> tuple[tuple[str, ...], int]:
    runs = []
    for _ in range(BASELINE_RUNS):
        result = tools.run_tests()
        if result.exit_code is None:
            raise ProposalRejected(f'Suíte pública não rodou: {result.error}')
        runs.append({n for n, (s, _) in parse_report(result.output).items() if s == 'PASSED'})
    return tuple(sorted(set.intersection(*runs))), BASELINE_RUNS


def generate_rubrics(case: IssueCase, tools: EvaluationTools, store: ArtifactStore,
                     proposer: Proposer, max_attempts: int = DEFAULT_MAX_ATTEMPTS
                     ) -> tuple[RubricSet, GenerationReport]:
    start, calls, failures = time.perf_counter(), 0, []
    meter = getattr(proposer, 'meter', None)  # proposer com LLM mede tokens; o fixo não
    before = meter.snapshot() if meter else None

    def report(status, attempts, baseline=()):
        tokens, own_calls = (None, None), 0
        if meter:
            now = meter.snapshot()
            tokens, own_calls = (now[0] - before[0], now[1] - before[1]), now[2] - before[2]
        return GenerationReport(case_id=case.case_id, status=status, attempts=attempts,
                                failures=tuple(failures), public_baseline=baseline,
                                metrics=Metrics(input_tokens=tokens[0], output_tokens=tokens[1],
                                                latency_seconds=time.perf_counter() - start,
                                                tool_calls=calls + own_calls))

    try:  # uma geração por caso: se já congelado, reutiliza
        return store.load(case.case_id).rubrics, report('reused', 0)
    except IntegrityError:
        pass

    try:
        baseline, calls = public_baseline(tools)
    except ProposalRejected as exc:
        failures.append(str(exc))
        raise InvalidCaseError(_recorded(store, report('invalid_case', 0))) from None

    feedback = None
    for attempt in range(1, max_attempts + 1):
        try:
            proposal = proposer(case, tools, feedback)
            calls += 1
            if tools.git_diff().output.strip():
                failures.append('Gerador editou o workspace de avaliação')
                raise InvalidCaseError(_recorded(store, report('invalid_case', attempt, baseline)))
            bundle = PrivateTestBundle(case_id=case.case_id, files=proposal.tests)
            rubrics = RubricSet(case_id=case.case_id, rubric_id=f'rubric-{case.case_id}',
                                criteria=proposal.criteria, private_test_bundle_id=f'tests-{case.case_id}',
                                private_test_sha256=bundle.digest())
            reproduction = tuple(sorted(proposal.reproduction_tests))
            check_consistency(rubrics, bundle, proposal.criterion_tests, reproduction)
            calls += 1
            run = tools.run_private_tests(bundle)
            if run.exit_code is None:
                raise ProposalRejected(f'Testes privados não rodaram: {run.error}')
            check_on_original(proposal, run.output)
        except (ValidationError, IntegrityError, ProposalRejected) as exc:
            feedback = f'Tentativa {attempt} rejeitada: {exc}'
            failures.append(feedback)
            continue
        store.freeze(rubrics, bundle, proposal.criterion_tests, reproduction, public_baseline=baseline)
        return rubrics, _recorded(store, report('frozen', attempt, baseline))
    raise InvalidCaseError(_recorded(store, report('invalid_case', max_attempts, baseline)))


def _recorded(store: ArtifactStore, report: GenerationReport) -> GenerationReport:
    store.record_generation(report.case_id, report.model_dump_json(indent=2))
    return report


def load_generation_reports(store: ArtifactStore) -> list[GenerationReport]:
    return [GenerationReport.model_validate_json(raw) for raw in store.generation_reports()]
