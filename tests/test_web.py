from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from proxy_pool.application.service import ProxyPoolService  # noqa: E402
from proxy_pool.config import Settings  # noqa: E402
from proxy_pool.domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus, VerificationResult  # noqa: E402
from proxy_pool.infrastructure.memory_repository import MemoryProxyRepository  # noqa: E402
from proxy_pool.web.app import create_app  # noqa: E402


class HealthyVerifier:
    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult:
        return VerificationResult(healthy=True, score=1.0)


class WebAppTest(unittest.TestCase):
    def test_health_ingest_and_random_lookup(self) -> None:
        repo = MemoryProxyRepository()
        service = ProxyPoolService(repository=repo, verifier=HealthyVerifier(), settings=Settings())
        app = create_app(service)
        client = TestClient(app)

        health = client.get("/health")
        ingest = client.post(
            "/proxies/ingest",
            json=[{"scheme": "http", "host": "api.test", "port": 8080, "region": "us"}],
        )
        verify = client.post("/proxies/verify")
        random_proxy = client.get("/proxies/random")

        self.assertEqual(health.status_code, 200)
        self.assertEqual(ingest.json()["ingested"], 1)
        self.assertEqual(verify.json()["verified"], 1)
        self.assertEqual(random_proxy.json()["status"], ProxyStatus.AVAILABLE.value)
        self.assertEqual(random_proxy.json()["endpoint"], "http://api.test:8080")

