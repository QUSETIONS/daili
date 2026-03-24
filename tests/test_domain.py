from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus  # noqa: E402


class ProxyDomainTest(unittest.TestCase):
    def test_parse_proxy_url(self) -> None:
        endpoint = ProxyEndpoint.from_url("http://user:pass@example.com:8080", region="us")

        self.assertEqual(endpoint.host, "example.com")
        self.assertEqual(endpoint.port, 8080)
        self.assertEqual(endpoint.username, "user")
        self.assertEqual(endpoint.password, "pass")
        self.assertEqual(endpoint.region, "us")

    def test_mark_available_resets_failure_count(self) -> None:
        endpoint = ProxyEndpoint(scheme="http", host="example.com", port=8080)
        record = ProxyRecord(endpoint=endpoint, failure_count=2)

        updated = record.mark_available(0.9)

        self.assertEqual(updated.status, ProxyStatus.AVAILABLE)
        self.assertEqual(updated.failure_count, 0)
        self.assertEqual(updated.score, 0.9)

