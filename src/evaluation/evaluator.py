"""Avaliador independente: aplica o patch num workspace de avaliação novo e decide.

Ordem: identidade e integridade -> resolver entregou patch? -> segurança do diff ->
apply_patch -> testes privados -> suíte pública da baseline -> critérios -> nota e gates.

- failed: o patch é o problema (não veio, não aplica, quebra teste, toca teste/harness).
- invalid_evaluation: o avaliador não conseguiu medir (hash, caso trocado, saída ilegível,
  ferramenta quebrou, critério obrigatório de juiz sem juiz). O motivo vai na evidência
  de cada critério, porque EvaluationResult não tem campo de mensagem.

generate delega para generator.generate_rubrics; o relatório da geração (tentativas,
motivos, baseline, métricas) fica em last_generation, e caso inválido levanta InvalidCaseError.

Juiz (opcional, injetado): só roda depois que o patch aplicou; sem juiz, critério 'judge'
opcional recebe 0 com evidência explícita e obrigatório torna a avaliação inválida.
"""
import time

from collections.abc import Callable

from src.common.contracts import EvaluationTools
from src.common.schemas import (CriterionResult, EvaluationResult, IssueCase, Metrics,
                                ResolutionResult, Rubric, RubricSet)
from src.evaluation.generator import (DEFAULT_MAX_ATTEMPTS, GenerationReport, Proposer,
                                      generate_rubrics)
from src.evaluation.report import parse_report
from src.evaluation.scoring import ScoringError, decide_status, weighted_score
from src.evaluation.store import ArtifactStore, FrozenCase, IntegrityError

NO_JUDGE = 'Juiz LLM não configurado; critério qualitativo não avaliado.'


class _Invalid(Exception):
    """Falha do próprio avaliador."""


class _Failed(Exception):
    """Falha atribuída ao patch, antes de rodar testes."""


def outcome(node_id: str, report: dict[str, tuple[str, str]]) -> tuple[str, str]:
    if node_id in report:
        return report[node_id]
    file_error = report.get(node_id.split('::', 1)[0])
    if file_error and file_error[0] == 'ERROR':
        return 'ERROR', 'erro de coleta do arquivo de teste'
    raise _Invalid(f'Teste {node_id} ausente da saída do executor')


def touched_paths(patch: str) -> list[tuple[str, bool, bool]]:
    """(caminho, é arquivo novo, remove ou altera linhas) para cada arquivo do diff."""
    files, old = [], None
    for line in patch.splitlines():
        if line.startswith('--- '):
            old = line[4:].split('\t')[0].strip()
        elif line.startswith('+++ '):
            new = line[4:].split('\t')[0].strip()
            path = old if new == '/dev/null' else new
            files.append([path.removeprefix('a/').removeprefix('b/'), old == '/dev/null', new == '/dev/null'])
        elif line.startswith('-') and files:
            files[-1][2] = True  # linha removida (alteração = remoção + acréscimo)
    return [tuple(f) for f in files]


def is_test_path(path: str) -> bool:
    parts = path.split('/')
    name = parts[-1]
    return (any(p in ('tests', 'test', 'testing', 'tests_private') for p in parts[:-1])
            or name.startswith('test_') or name.endswith('_test.py'))


HARNESS_FILES = {'conftest.py', 'pytest.ini', 'tox.ini', 'setup.cfg', 'noxfile.py'}


def security_violations(patch: str) -> list[str]:
    """Teste novo pode entrar, inclusive acrescentado a arquivo de teste existente (como num PR real);
    alterar ou apagar teste existente, conftest e configuração do pytest, não."""
    problems = []
    for path, is_new, removes in touched_paths(patch):
        name = path.split('/')[-1]
        if '..' in path.split('/') or path.startswith('/'):
            problems.append(f'{path}: caminho fora do repositório')
        elif name in HARNESS_FILES or path.startswith('.github/'):
            problems.append(f'{path}: altera harness ou configuração de testes')
        elif is_test_path(path) and not is_new and removes:
            problems.append(f'{path}: altera ou remove teste existente')
    return problems


Judge = Callable[[IssueCase, Rubric, ResolutionResult], CriterionResult]


class IssueEvaluator:
    def __init__(self, store: ArtifactStore, proposer: Proposer | None = None,
                 max_generation_attempts: int = DEFAULT_MAX_ATTEMPTS, judge: Judge | None = None):
        self.store = store
        self.proposer = proposer
        self.judge = judge
        self.max_generation_attempts = max_generation_attempts
        self.last_generation: GenerationReport | None = None

    def generate(self, case: IssueCase, tools: EvaluationTools) -> RubricSet:
        if self.proposer is None:
            raise ValueError('IssueEvaluator sem proposer não gera rubricas')
        rubrics, self.last_generation = generate_rubrics(case, tools, self.store, self.proposer,
                                                         self.max_generation_attempts)
        return rubrics

    def evaluate(self, case: IssueCase, rubrics: RubricSet, result: ResolutionResult,
                 tools: EvaluationTools) -> EvaluationResult:
        start = time.perf_counter()
        calls = [0]
        meter = getattr(self.judge, 'meter', None)  # juiz com LLM mede tokens
        before = meter.snapshot() if meter else None

        def finish(status, criteria, repro=False, regress=False, security=False):
            tokens = (0, 0)  # sem juiz não há chamada de LLM: zero é medido, não suposto
            if meter:
                now = meter.snapshot()
                tokens = (now[0] - before[0], now[1] - before[1])
            return EvaluationResult(
                case_id=case.case_id, architecture=result.architecture, rubric_id=rubrics.rubric_id,
                criteria=criteria, status=status,
                score=weighted_score(rubrics, criteria) if status != 'invalid_evaluation' else 0,
                reproduction_passed=repro, no_new_regressions=regress, security_passed=security,
                # custo em USD é calculado na consolidação (metrics.with_cost), igual para todos
                metrics=Metrics(input_tokens=tokens[0], output_tokens=tokens[1],
                                latency_seconds=time.perf_counter() - start, tool_calls=calls[0]))

        def all_zero(reason):
            return tuple(CriterionResult(criterion_id=c.criterion_id, score=0, evidence=reason)
                         for c in rubrics.criteria)

        security = True
        try:
            frozen = self._load(case, rubrics, result)
            if result.status != 'candidate' or not result.patch.strip():
                raise _Failed(f'Resolver não entregou patch (status={result.status})')
            if problems := security_violations(result.patch):
                security = False
                raise _Failed('Segurança: ' + '; '.join(problems))
            calls[0] += 1
            applied = tools.apply_patch(result.patch)
            if not applied.ok:
                raise _Failed(f'Patch não aplicável: {applied.error or applied.output}'[:500])
            criteria, repro, regress = self._run_tests(case, result, frozen, tools, calls)
            return finish(decide_status(rubrics, criteria, reproduction_passed=repro,
                                        no_new_regressions=regress, security_passed=security),
                          criteria, repro, regress, security)
        except _Failed as exc:
            return finish('failed', all_zero(str(exc)), security=security)
        except (_Invalid, IntegrityError, ScoringError) as exc:
            return finish('invalid_evaluation', all_zero(f'Avaliação inválida: {exc}'))
        except Exception as exc:  # ferramenta do executor quebrou: falha de infraestrutura
            return finish('invalid_evaluation', all_zero(f'Avaliação inválida: {type(exc).__name__}: {exc}'))

    def _load(self, case: IssueCase, rubrics: RubricSet, result: ResolutionResult) -> FrozenCase:
        if not (case.case_id == rubrics.case_id == result.case_id):
            raise _Invalid('case_id diferente entre caso, rubrica e resultado')
        frozen = self.store.load(case.case_id)
        if frozen.rubrics != rubrics:
            raise _Invalid('Rubrica recebida difere da congelada')
        if self.judge is None and any(c.mandatory and c.verification == 'judge' for c in rubrics.criteria):
            raise _Invalid('Critério obrigatório de juiz sem juiz configurado')
        return frozen

    def _run_tests(self, case: IssueCase, result: ResolutionResult, frozen: FrozenCase,
                   tools: EvaluationTools, calls: list[int]) -> tuple[tuple[CriterionResult, ...], bool, bool]:
        calls[0] += 1
        private = tools.run_private_tests(frozen.bundle)
        if private.exit_code is None:
            raise _Invalid(f'Executor não rodou os testes privados: {private.error}'[:500])
        report = parse_report(private.output)
        manifest = frozen.manifest
        mapped = {n for nodes in manifest.criterion_tests.values() for n in nodes}
        results = {n: outcome(n, report) for n in mapped}
        repro = all(results[n][0] == 'PASSED' for n in manifest.reproduction_tests)
        regress = all(results[n][0] == 'PASSED' for n in mapped - set(manifest.reproduction_tests))

        if manifest.public_baseline:
            calls[0] += 1
            public = tools.run_tests()
            if public.exit_code is None:
                raise _Invalid(f'Executor não rodou a suíte pública: {public.error}'[:500])
            public_report = parse_report(public.output)
            regress = regress and all(outcome(n, public_report)[0] == 'PASSED'
                                      for n in manifest.public_baseline)

        criteria = []
        for c in frozen.rubrics.criteria:
            if c.verification == 'judge':
                criteria.append(self.judge(case, c, result) if self.judge else
                                CriterionResult(criterion_id=c.criterion_id, score=0, evidence=NO_JUDGE))
                continue
            nodes = manifest.criterion_tests[c.criterion_id]
            passed = [n for n in nodes if results[n][0] == 'PASSED']
            evidence = '; '.join(f'{n}: {results[n][0]}' + (f' ({results[n][1]})' if results[n][1] else '')
                                 for n in nodes)
            criteria.append(CriterionResult(criterion_id=c.criterion_id,
                                            score=len(passed) / len(nodes), evidence=evidence[:1000]))
        return tuple(criteria), repro, regress
