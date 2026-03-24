from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.application.service import ProxyPoolService  # noqa: E402
from proxy_pool.config import Settings  # noqa: E402
from proxy_pool.domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus, VerificationResult  # noqa: E402
from proxy_pool.infrastructure.memory_repository import MemoryProxyRepository  # noqa: E402


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 3, 22, 12, 0, tzinfo=timezone.utc)


class StubVerifier:
    def __init__(self, outcomes: dict[str, VerificationResult]) -> None:
        self._outcomes = outcomes

    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult:
        return self._outcomes.get(endpoint.key, VerificationResult(healthy=False, reason="missing"))


class ProxyServiceTest(unittest.TestCase):
    def test_verify_pending_moves_healthy_record_to_available(self) -> None:
        repo = MemoryProxyRepository()
        endpoint = ProxyEndpoint(scheme="http", host="one.test", port=8000, region="us")
        repo.upsert(ProxyRecord(endpoint=endpoint))
        service = ProxyPoolService(
            repository=repo,
            verifier=StubVerifier({endpoint.key: VerificationResult(healthy=True, score=0.8)}),
            settings=Settings(max_failures=2),
            clock=FixedClock(),
        )

        processed = service.verify_pending()
        record = repo.get(endpoint.key)

        self.assertEqual(processed, 1)
        self.assertIsNotNone(record)
        self.assertEqual(record.status, ProxyStatus.AVAILABLE)
        self.assertEqual(record.score, 0.8)

    def test_acquire_prefers_matching_region_and_high_score(self) -> None:
        repo = MemoryProxyRepository()
        first = ProxyEndpoint(scheme="http", host="us.test", port=8000, region="us")
        second = ProxyEndpoint(scheme="http", host="eu.test", port=8001, region="eu")
        repo.upsert(ProxyRecord(endpoint=first, status=ProxyStatus.AVAILABLE, score=0.7))
        repo.upsert(ProxyRecord(endpoint=second, status=ProxyStatus.AVAILABLE, score=0.9))
        service = ProxyPoolService(
            repository=repo,
            verifier=StubVerifier({}),
            settings=Settings(),
            clock=FixedClock(),
        )

        record = service.acquire(region="us")

        self.assertIsNotNone(record)
        self.assertEqual(record.endpoint.region, "us")

    def test_failed_proxy_is_blacklisted_after_threshold(self) -> None:
        repo = MemoryProxyRepository()
        endpoint = ProxyEndpoint(scheme="http", host="bad.test", port=8000)
        repo.upsert(ProxyRecord(endpoint=endpoint))
        service = ProxyPoolService(
            repository=repo,
            verifier=StubVerifier({endpoint.key: VerificationResult(healthy=False, reason="timeout")}),
            settings=Settings(max_failures=1),
            clock=FixedClock(),
        )

        service.verify_pending()
        record = repo.get(endpoint.key)

        self.assertIsNotNone(record)
        self.assertEqual(record.status, ProxyStatus.BLACKLISTED)
        self.assertEqual(record.failure_count, 1)
