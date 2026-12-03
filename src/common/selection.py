"""
Deterministic issue selection after agent classification.

Ensures reproducible selection using a fixed seed.
"""

import random
from collections.abc import Sequence


def choose_issue(ids: Sequence[int], seed: int) -> int:
    candidates = sorted(set(ids))

    if not candidates:
        raise ValueError("No eligible issues")

    return random.Random(seed).choice(candidates)