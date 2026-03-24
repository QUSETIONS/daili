"""Enhanced ProxyPoolService — integrates P2C routing, circuit breaker, sticky sessions.

Combines the best of:
- Resin: P2C selection, platform isolation, circuit breaker
- easy_proxies: sequential/random/balance strategies
- PoolX: workspace-style platform management
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterable

from ..config import Settings
from ..domain.platform import DEFAULT_PLATFORM, Platform
from ..domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus
from ..domain.routing import RoutingStrategy, p2c_select
from .circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from .ports import Clock, ProxyRepository, ProxyVerifier
from .sticky_router import StickyRouter

logger = logging.getLogger("proxy_pool.application.service")


@dataclass(slots=True)
class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


@dataclass(slots=True)
class ProxyPoolService:
    repository: ProxyRepository
    verifier: ProxyVerifier
    settings: Settings
    clock: Clock = field(default_factory=SystemClock)
    # ─── New components ───
    circuit_breaker: CircuitBreaker = field(default_factory=CircuitBreaker)
    sticky_router: StickyRouter = field(default_factory=StickyRouter)
    _platforms: dict[str, Platform] = field(default_factory=lambda: {DEFAULT_PLATFORM.id: DEFAULT_PLATFORM})

    # ─── Platform management (from Resin/PoolX) ───

    def add_platform(self, platform: Platform) -> None:
        self._platforms[platform.id] = platform
        logger.info(f"Platform added: {platform.name} (id={platform.id})")

    def remove_platform(self, platform_id: str) -> bool:
        if platform_id == DEFAULT_PLATFORM.id:
            return False  # Cannot remove default
        return self._platforms.pop(platform_id, None) is not None

    def list_platforms(self) -> list[Platform]:
        return list(self._platforms.values())

    def get_platform(self, platform_id: str) -> Platform | None:
        return self._platforms.get(platform_id)

    def get_platform_nodes(self, platform_id: str) -> list[ProxyRecord]:
        """Get routable nodes for a platform (filtered + healthy)."""
        platform = self._platforms.get(platform_id)
        if not platform:
            return []
        all_records = self.repository.list_by_status(ProxyStatus.AVAILABLE)
        golden = self.repository.list_by_status(ProxyStatus.GOLDEN)
        candidates = all_records + golden
        return [r for r in candidates if platform.matches(r)]

    # ─── Ingest ───

    def ingest(self, endpoints: Iterable[ProxyEndpoint], source: str | None = None) -> int:
        count = 0
        for endpoint in endpoints:
            existing = self.repository.get(endpoint.key)
            if existing is None:
                self.repository.upsert(ProxyRecord(
                    endpoint=endpoint,
                    source=source,
                    region=endpoint.region,
                ))
            else:
                # Preserve existing state, update endpoint
                self.repository.upsert(ProxyRecord(
                    endpoint=endpoint,
                    status=existing.status,
                    score=existing.score,
                    failure_count=existing.failure_count,
                    last_checked_at=existing.last_checked_at,
                    last_error=existing.last_error,
                    egress_ip=existing.egress_ip,
                    region=existing.region or endpoint.region,
                    tags=existing.tags,
                    avg_latency_ms=existing.avg_latency_ms,
                    circuit_open_since=existing.circuit_open_since,
                    source=source or existing.source,
                ))
            count += 1
        return count

    def list_all(self) -> list[ProxyRecord]:
        return self.repository.list_all()

    def stats(self) -> dict[str, int]:
        records = self.repository.list_all()
        stats = {status.value: 0 for status in ProxyStatus}
        for record in records:
            stats[record.status.value] = stats.get(record.status.value, 0) + 1
        stats["total"] = len(records)
        stats["platforms"] = len(self._platforms)
        stats["active_leases"] = self.sticky_router.stats().get("active_leases", 0)
        return stats

    # ─── Verification (enhanced with circuit breaker) ───

    def verify_pending(self, limit: int | None = None) -> int:
        import concurrent.futures

        pending = self.repository.list_by_status(ProxyStatus.PENDING)
        batch = pending[: limit or self.settings.check_limit]

        def _verify_single_record(record):
            now = self.clock.now()
            self.repository.upsert(record.mark_checking(now))
            result = self.verifier.verify(record.endpoint)
            if result.healthy:
                updated = self.circuit_breaker.record_success(
                    record, result.score, egress_ip=result.egress_ip or None,
                )
                # Apply latency if available
                if result.latency_ms is not None:
                    updated = ProxyRecord(
                        endpoint=updated.endpoint, status=updated.status,
                        score=updated.score, failure_count=updated.failure_count,
                        last_checked_at=updated.last_checked_at, last_error=updated.last_error,
                        egress_ip=updated.egress_ip, region=updated.region,
                        tags=updated.tags, avg_latency_ms=result.latency_ms,
                        lease_count=updated.lease_count,
                        circuit_open_since=updated.circuit_open_since,
                        source=updated.source,
                    )
                self.repository.upsert(updated)
            else:
                updated = self.circuit_breaker.record_failure(record, result.reason or "failed")
                self.repository.upsert(updated)

        with concurrent.futures.ThreadPoolExecutor(max_workers=200) as executor:
            list(executor.map(_verify_single_record, batch))

        return len(batch)

    # ─── P2C Acquire (from Resin) ───

    def acquire(
        self,
        platform_id: str | None = None,
        account: str | None = None,
        region: str | None = None,
    ) -> ProxyRecord | None:
        """Acquire a proxy using P2C routing with optional sticky session.

        Args:
            platform_id: Platform to route through (default platform if None)
            account: Business identity for sticky session (random if None)
            region: Optional region filter

        Returns:
            Selected ProxyRecord or None
        """
        pid = platform_id or DEFAULT_PLATFORM.id
        platform = self._platforms.get(pid)
        if not platform:
            return None

        candidates = self.get_platform_nodes(pid)

        # Optional region filter
        if region:
            regional = [r for r in candidates if (r.region or "").lower() == region.lower()]
            if regional:
                candidates = regional

        # Use sticky router (handles both sticky and random cases)
        return self.sticky_router.route(platform, candidates, account)

    def release(self, key: str) -> ProxyRecord | None:
        """Release a leased proxy back to available."""
        record = self.repository.get(key)
        if record is None or record.status != ProxyStatus.LEASED:
            return None
        released = record.release(self.clock.now())
        self.repository.upsert(released)
        return released

    # ─── Circuit breaker probing ───

    def probe_circuit_open(self, limit: int = 50) -> int:
        """Probe circuit-open proxies for recovery (from Resin).

        This should be called periodically by the worker.
        """
        import concurrent.futures

        fused = self.repository.list_by_status(ProxyStatus.CIRCUIT_OPEN)
        batch = fused[:limit]
        recovered = 0

        def _probe_one(record):
            nonlocal recovered
            result = self.verifier.verify(record.endpoint)
            if result.healthy:
                updated = self.circuit_breaker.record_success(
                    record, result.score, egress_ip=result.egress_ip,
                )
                self.repository.upsert(updated)
                recovered += 1
            # If probe fails, keep circuit open (don't increment failure count)

        with concurrent.futures.ThreadPoolExecutor(max_workers=50) as executor:
            list(executor.map(_probe_one, batch))

        logger.info(f"Probed {len(batch)} circuit-open proxies, recovered {recovered}")
        return recovered

    # ─── Blacklist management ───

    def recycle_blacklisted(self, cooldown_seconds: float = 600.0) -> int:
        blacklisted = self.repository.list_by_status(ProxyStatus.BLACKLISTED)
        now = self.clock.now()
        cooldown = timedelta(seconds=cooldown_seconds)
        recycled = 0
        for record in blacklisted:
            if record.last_checked_at and (now - record.last_checked_at) > cooldown:
                refreshed = ProxyRecord(
                    endpoint=record.endpoint, status=ProxyStatus.PENDING,
                    score=0.0, failure_count=0, last_checked_at=now,
                    source=record.source,
                )
                self.repository.upsert(refreshed)
                recycled += 1
        return recycled

    # ─── Golden tier (unchanged) ───

    def promote_to_golden(self) -> int:
        import concurrent.futures
        from ..infrastructure.deep_ai_verifier import DeepAIVerifier

        deep_verifier = DeepAIVerifier(timeout_seconds=8.0, min_pass=2)
        available = self.repository.list_by_status(ProxyStatus.AVAILABLE)
        if not available:
            return 0
        promoted = 0

        def _deep_check(record):
            nonlocal promoted
            result = deep_verifier.verify(record.endpoint)
            now = self.clock.now()
            if result.healthy:
                updated = record.promote_golden(result.score, now)
                self.repository.upsert(updated)
                promoted += 1

        with concurrent.futures.ThreadPoolExecutor(max_workers=30) as executor:
            list(executor.map(_deep_check, available))

        return promoted

    def lease_golden(self, region: str | None = None) -> ProxyRecord | None:
        golden = self.repository.list_by_status(ProxyStatus.GOLDEN)
        if not golden:
            return None
        candidates = golden
        if region is not None:
            regional = [r for r in golden if r.endpoint.region == region]
            if regional:
                candidates = regional
        best = max(candidates, key=_ranking_key)
        leased = best.lease(self.clock.now())
        self.repository.upsert(leased)
        return leased

    def release_golden(self, key: str) -> ProxyRecord | None:
        record = self.repository.get(key)
        if record is None or record.status != ProxyStatus.LEASED:
            return None
        released = record.release(self.clock.now())
        self.repository.upsert(released)
        return released

    def blacklist(self, key: str, reason: str) -> ProxyRecord | None:
        record = self.repository.get(key)
        if record is None:
            return None
        updated = record.blacklist(reason, self.clock.now())
        self.repository.upsert(updated)
        return updated


def _ranking_key(record: ProxyRecord) -> tuple[float, int, float]:
    checked = record.last_checked_at.timestamp() if record.last_checked_at is not None else 0.0
    return (record.score, -record.failure_count, checked)
