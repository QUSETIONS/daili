from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.application.service import ProxyPoolService  # noqa: E402
from proxy_pool.config import Settings  # noqa: E402
from proxy_pool.domain.proxy import ProxyEndpoint, VerificationResult  # noqa: E402
from proxy_pool.infrastructure.memory_repository import MemoryProxyRepository  # noqa: E402


class StaticSource:
    def __init__(self, endpoints: list[ProxyEndpoint]) -> None:
        self._endpoints = endpoints

    def collect(self) -> list[ProxyEndpoint]:
        return list(self._endpoints)


class AlwaysHealthyVerifier:
    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult:
        return VerificationResult(healthy=True, score=0.9)


class FakeSleeper:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


class WorkerTest(unittest.TestCase):
    def test_run_once_ingests_and_verifies_source_records(self) -> None:
        from proxy_pool.worker import ProxyPoolScheduler, ProxyPoolWorker

        endpoint = ProxyEndpoint(scheme="http", host="source.test", port=8080)
        service = ProxyPoolService(repository=MemoryProxyRepository(), verifier=AlwaysHealthyVerifier(), settings=Settings())
        worker = ProxyPoolWorker(service=service, source=StaticSource([endpoint]))

        result = worker.run_once()
        record = service.repository.get(endpoint.key)

        self.assertEqual(result.ingested, 1)
        self.assertEqual(result.verified, 1)
        self.assertIsNotNone(record)
        self.assertEqual(record.endpoint.host, "source.test")

        sleeper = FakeSleeper()
        scheduler = ProxyPoolScheduler(worker=worker, interval_seconds=5.0, sleeper=sleeper)
        runs = scheduler.run_iterations(2)

        self.assertEqual(runs, 2)
        self.assertEqual(sleeper.calls, [5.0])

