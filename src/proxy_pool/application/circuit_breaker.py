"""Circuit breaker — inspired by Resin's counter-based fuse with active probe recovery.

Key design from Resin:
- Consecutive failures >= threshold → fuse open (remove from routing pool)
- Active probe continues → single success → fuse close (re-enter pool)
- New nodes default to fused state, need first probe pass to join
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from ..domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus

logger = logging.getLogger("proxy_pool.application.circuit_breaker")


@dataclass(slots=True)
class CircuitBreakerConfig:
    max_consecutive_failures: int = 3
    probe_interval_seconds: float = 60.0
    probe_timeout_seconds: float = 8.0
    probe_url: str = "https://api.ipify.org?format=json"
    max_concurrent_probes: int = 50


class CircuitBreaker:
    """Manages circuit-open proxies with active probe recovery.

    From Resin's design:
    1. RecordResult(success=false) → increment failure count
    2. failure_count >= threshold → CIRCUIT_OPEN
    3. ProbeManager probes circuit-open nodes periodically
    4. RecordResult(success=true) → reset failure count → AVAILABLE
    """

    def __init__(self, config: CircuitBreakerConfig | None = None) -> None:
        self.config = config or CircuitBreakerConfig()

    def record_failure(self, record: ProxyRecord, reason: str = "request failed") -> ProxyRecord:
        """Record a proxy failure. Returns updated record (possibly circuit-open)."""
        return record.mark_failed(reason, max_failures=self.config.max_consecutive_failures)

    def record_success(self, record: ProxyRecord, score: float = 1.0,
                       egress_ip: str | None = None) -> ProxyRecord:
        """Record a proxy success. If circuit was open, close it."""
        if record.is_circuit_open:
            logger.info(f"Circuit recovered: {record.identity} (was open since {record.circuit_open_since})")
            return record.recover_from_circuit(score, egress_ip)
        return record.mark_available(score, egress_ip)

    async def probe_single(self, endpoint: ProxyEndpoint) -> tuple[bool, str | None, float | None]:
        """Probe a single proxy. Returns (success, egress_ip, latency_ms)."""
        try:
            start = time.monotonic()
            async with httpx.AsyncClient(
                proxies={
                    "http://": endpoint.as_url(),
                    "https://": endpoint.as_url(),
                },
                timeout=self.config.probe_timeout_seconds,
            ) as client:
                resp = await client.get(self.config.probe_url)
                elapsed_ms = (time.monotonic() - start) * 1000
                if resp.status_code == 200:
                    try:
                        data = resp.json()
                        egress_ip = data.get("ip")
                    except Exception:
                        egress_ip = resp.text.strip()[:45]
                    return True, egress_ip, elapsed_ms
                return False, None, None
        except Exception as e:
            logger.debug(f"Probe failed for {endpoint.key}: {e}")
            return False, None, None

    async def probe_batch(
        self,
        records: list[ProxyRecord],
        callback=None,
    ) -> list[tuple[ProxyRecord, bool, str | None, float | None]]:
        """Probe a batch of proxies concurrently.

        Args:
            records: Proxies to probe
            callback: Optional async fn(record, success, egress_ip, latency_ms) called after each probe

        Returns list of (record, success, egress_ip, latency_ms) tuples.
        """
        semaphore = asyncio.Semaphore(self.config.max_concurrent_probes)
        results: list[tuple[ProxyRecord, bool, str | None, float | None]] = []

        async def _probe_one(record: ProxyRecord):
            async with semaphore:
                success, egress_ip, latency = await self.probe_single(record.endpoint)
                results.append((record, success, egress_ip, latency))
                if callback:
                    await callback(record, success, egress_ip, latency)

        await asyncio.gather(*[_probe_one(r) for r in records])
        return results
