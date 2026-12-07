"""Nota ponderada e decisão de aprovação, sem I/O.

Nota = soma(peso * score) com pesos que somam 100 e score de 0 a 1 por critério.
Aprovação não depende da nota: exige os três gates e score 1 em todo critério obrigatório.
"""
from typing import Literal

from src.common.schemas import CriterionResult, RubricSet


class ScoringError(ValueError):
    """Resultados não correspondem à rubrica; o chamador marca invalid_evaluation."""


def check_results_match(rubrics: RubricSet, results: tuple[CriterionResult, ...]) -> None:
    expected = [c.criterion_id for c in rubrics.criteria]
    got = [r.criterion_id for r in results]
    if len(set(got)) != len(got):
        raise ScoringError('Critério avaliado mais de uma vez')
    if set(got) != set(expected):
        raise ScoringError(f'Critérios avaliados {sorted(got)} diferem da rubrica {sorted(expected)}')


def weighted_score(rubrics: RubricSet, results: tuple[CriterionResult, ...]) -> float:
    check_results_match(rubrics, results)
    by_id = {r.criterion_id: r.score for r in results}
    # arredonda para não carregar ruído de ponto flutuante (ex.: 94.99999999)
    return round(sum(c.weight * by_id[c.criterion_id] for c in rubrics.criteria), 6)


def decide_status(rubrics: RubricSet, results: tuple[CriterionResult, ...], *,
                  reproduction_passed: bool, no_new_regressions: bool,
                  security_passed: bool) -> Literal['passed', 'failed']:
    check_results_match(rubrics, results)
    by_id = {r.criterion_id: r.score for r in results}
    mandatory_ok = all(by_id[c.criterion_id] == 1 for c in rubrics.criteria if c.mandatory)
    gates_ok = reproduction_passed and no_new_regressions and security_passed
    return 'passed' if mandatory_ok and gates_ok else 'failed'
