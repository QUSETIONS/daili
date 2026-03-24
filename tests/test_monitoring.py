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


class PassiveVerifier:
    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult:
        return VerificationResult(healthy=True, score=1.0)


class MonitoringTest(unittest.TestCase):
    def test_metrics_and_dashboard_render_current_pool_state(self) -> None:
        repo = MemoryProxyRepository()
        repo.upsert(ProxyRecord(endpoint=ProxyEndpoint(scheme="http", host="one.test", port=8080), status=ProxyStatus.AVAILABLE, score=0.9))
        repo.upsert(ProxyRecord(endpoint=ProxyEndpoint(scheme="http", host="two.test", port=8081), status=ProxyStatus.BLACKLISTED, score=0.1))
        service = ProxyPoolService(repository=repo, verifier=PassiveVerifier(), settings=Settings())
        app = create_app(service)
        client = TestClient(app)

        metrics = client.get("/metrics")
        dashboard = client.get("/dashboard")

        self.assertEqual(metrics.status_code, 200)
        self.assertIn("proxy_pool_proxies_total 2", metrics.text)
        self.assertIn("proxy_pool_proxies_available 1", metrics.text)
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("Proxy Pool Dashboard", dashboard.text)
        self.assertIn("available", dashboard.text.lower())

