"""P2C routing algorithm and TD-EWMA latency computation.

Inspired by Resin's Power of Two Choices with latency-weighted scoring.
"""

from __future__ import annotations

import random
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .proxy import ProxyRecord


class RoutingStrategy(str, Enum):
    BALANCED = "balanced"
    PREFER_LOW_LATENCY = "prefer_low_latency"
    PREFER_IDLE_IP = "prefer_idle_ip"
    RANDOM = "random"
    SEQUENTIAL = "sequential"  # From easy_proxies


def p2c_select(
    candidates: list[ProxyRecord],
    strategy: RoutingStrategy = RoutingStrategy.BALANCED,
) -> ProxyRecord | None:
    """Power of Two Choices selection (from Resin).

    Instead of sorting all candidates O(n log n), pick 2 random and compare O(1).
    This provides near-optimal load distribution with minimal overhead.
    """
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    if strategy == RoutingStrategy.RANDOM:
        return random.choice(candidates)

    a, b = random.sample(candidates, 2)
    score_a = _compute_score(a, strategy)
    score_b = _compute_score(b, strategy)
    return a if score_a <= score_b else b


def _compute_score(proxy: ProxyRecord, strategy: RoutingStrategy) -> float:
    """Compute routing score. Lower is better.

    From Resin:
    - BALANCED: Score = (LeaseCount + 1) × Latency
    - PREFER_LOW_LATENCY: Score = Latency
    - PREFER_IDLE_IP: Score = LeaseCount
    """
    latency = proxy.avg_latency_ms or 1000.0  # Default 1s if unknown
    lease_count = proxy.lease_count

    if strategy == RoutingStrategy.PREFER_LOW_LATENCY:
        return latency
    elif strategy == RoutingStrategy.PREFER_IDLE_IP:
        return float(lease_count)
    else:  # BALANCED
        return (lease_count + 1) * latency


class SequentialSelector:
    """Sequential round-robin selector (from easy_proxies)."""

    def __init__(self) -> None:
        self._index = 0

    def select(self, candidates: list[ProxyRecord]) -> ProxyRecord | None:
        if not candidates:
            return None
        proxy = candidates[self._index % len(candidates)]
        self._index += 1
        return proxy
