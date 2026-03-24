"""Enhanced proxy domain model — combines best practices from Resin, easy_proxies, and PoolX."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, Optional
from urllib.parse import urlparse


class ProxyStatus(str, Enum):
    PENDING = "pending"
    AVAILABLE = "available"
    CHECKING = "checking"
    BLACKLISTED = "blacklisted"
    GOLDEN = "golden"
    LEASED = "leased"
    CIRCUIT_OPEN = "circuit_open"  # From Resin: fused — awaiting probe recovery


@dataclass(frozen=True, slots=True)
class ProxyEndpoint:
    scheme: str
    host: str
    port: int
    username: str | None = None
    password: str | None = None
    region: str | None = None

    @property
    def key(self) -> str:
        auth = ""
        if self.username:
            auth = self.username
            if self.password:
                auth = f"{auth}:{self.password}"
            auth = f"{auth}@"
        return f"{self.scheme}://{auth}{self.host}:{self.port}"

    def as_url(self) -> str:
        return self.key

    @classmethod
    def from_url(cls, url: str, region: str | None = None) -> "ProxyEndpoint":
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.hostname or not parsed.port:
            raise ValueError(f"invalid proxy url: {url}")
        return cls(
            scheme=parsed.scheme,
            host=parsed.hostname,
            port=parsed.port,
            username=parsed.username,
            password=parsed.password,
            region=region,
        )


# ─── TD-EWMA Latency (from Resin) ───
@dataclass(slots=True)
class LatencyStats:
    """Time-Decay Exponentially Weighted Moving Average latency per domain."""
    ewma_ms: float = 0.0
    last_updated: float = 0.0  # Unix timestamp
    sample_count: int = 0

    def update(self, latency_ms: float, decay_window_s: float = 300.0) -> None:
        now = datetime.now(timezone.utc).timestamp()
        if self.sample_count == 0:
            self.ewma_ms = latency_ms
        else:
            dt = now - self.last_updated
            weight = math.exp(-dt / decay_window_s) if dt > 0 else 0.5
            self.ewma_ms = self.ewma_ms * weight + latency_ms * (1 - weight)
        self.last_updated = now
        self.sample_count += 1


@dataclass(frozen=True, slots=True)
class VerificationResult:
    healthy: bool
    score: float = 0.0
    latency_ms: float | None = None
    egress_ip: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ProxyRecord:
    endpoint: ProxyEndpoint
    status: ProxyStatus = ProxyStatus.PENDING
    score: float = 0.0
    failure_count: int = 0
    last_checked_at: datetime | None = None
    last_error: str | None = None
    # ─── New fields from Resin / easy_proxies ───
    egress_ip: str | None = None
    region: str | None = None
    tags: tuple[str, ...] = ()
    avg_latency_ms: float | None = None
    lease_count: int = 0  # How many active leases use this egress IP
    circuit_open_since: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    source: str | None = None  # Which scraper/subscription provided this

    @property
    def identity(self) -> str:
        return self.endpoint.key

    @property
    def is_circuit_open(self) -> bool:
        return self.circuit_open_since is not None

    def mark_checking(self, checked_at: datetime | None = None) -> "ProxyRecord":
        return replace(self, status=ProxyStatus.CHECKING, last_checked_at=checked_at or _utcnow())

    def mark_available(self, score: float, egress_ip: str | None = None,
                       latency_ms: float | None = None, region: str | None = None,
                       checked_at: datetime | None = None) -> "ProxyRecord":
        return replace(
            self, status=ProxyStatus.AVAILABLE,
            score=max(score, 0.0), failure_count=0,
            egress_ip=egress_ip or self.egress_ip,
            avg_latency_ms=latency_ms or self.avg_latency_ms,
            region=region or self.region,
            last_checked_at=checked_at or _utcnow(),
            last_error=None, circuit_open_since=None,
        )

    def mark_failed(self, reason: str, max_failures: int = 3,
                    checked_at: datetime | None = None) -> "ProxyRecord":
        new_count = self.failure_count + 1
        # From Resin: consecutive failures >= threshold → circuit open
        if new_count >= max_failures:
            return replace(
                self, status=ProxyStatus.CIRCUIT_OPEN,
                failure_count=new_count,
                circuit_open_since=_utcnow(),
                last_checked_at=checked_at or _utcnow(),
                last_error=reason,
            )
        return replace(
            self, status=ProxyStatus.PENDING,
            score=max(self.score - 0.2, 0.0),
            failure_count=new_count,
            last_checked_at=checked_at or _utcnow(),
            last_error=reason,
        )

    def recover_from_circuit(self, score: float, egress_ip: str | None = None,
                             checked_at: datetime | None = None) -> "ProxyRecord":
        """From Resin: single probe success → circuit closes → re-enter routing pool."""
        return replace(
            self, status=ProxyStatus.AVAILABLE,
            score=max(score, 0.0), failure_count=0,
            circuit_open_since=None, egress_ip=egress_ip or self.egress_ip,
            last_checked_at=checked_at or _utcnow(), last_error=None,
        )

    def blacklist(self, reason: str, checked_at: datetime | None = None) -> "ProxyRecord":
        return replace(
            self, status=ProxyStatus.BLACKLISTED,
            last_checked_at=checked_at or _utcnow(), last_error=reason,
        )

    def promote_golden(self, score: float, checked_at: datetime | None = None) -> "ProxyRecord":
        return replace(
            self, status=ProxyStatus.GOLDEN,
            score=max(score, 0.0), failure_count=0,
            last_checked_at=checked_at or _utcnow(), last_error=None,
        )

    def lease(self, checked_at: datetime | None = None) -> "ProxyRecord":
        return replace(
            self, status=ProxyStatus.LEASED,
            lease_count=self.lease_count + 1,
            last_checked_at=checked_at or _utcnow(),
        )

    def release(self, checked_at: datetime | None = None) -> "ProxyRecord":
        return replace(
            self, status=ProxyStatus.GOLDEN,
            lease_count=max(self.lease_count - 1, 0),
            last_checked_at=checked_at or _utcnow(),
        )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)
