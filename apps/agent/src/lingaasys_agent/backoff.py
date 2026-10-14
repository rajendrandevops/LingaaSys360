"""Bounded reconnect delay with injected jitter for deterministic tests."""

import random
from collections.abc import Callable


def retry_delay(
    base: float, maximum: float, jitter: Callable[[], float] = random.random
) -> float:
    sample = min(max(jitter(), 0.0), 1.0)
    return min(maximum, base * (0.8 + 0.4 * sample))
