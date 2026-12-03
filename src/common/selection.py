"""Seleção determinística depois da classificação pelo agente."""
import random
from collections.abc import Sequence
def choose_issue(ids: Sequence[int], seed: int) -> int:
    candidates = sorted(set(ids))
    if not candidates:
        raise ValueError('Nenhuma issue elegível')
    return random.Random(seed).choice(candidates)
