from __future__ import annotations

import sys
from pathlib import Path
import unittest

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.infrastructure.http_api_source import HttpApiProxySource  # noqa: E402


class HttpApiProxySourceTest(unittest.TestCase):
    def test_collect_parses_common_vendor_payload_shapes(self) -> None:
        payload = {
            "data": [
                {"ip": "1.1.1.1", "port": 8080, "region": "us"},
                {"url": "https://two.test:8443", "region": "eu"},
            ]
        }

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/proxies")
            return httpx.Response(200, json=payload)

        source = HttpApiProxySource(
            url="https://vendor.example/proxies",
            items_path="data",
            host_field="ip",
            url_field="url",
            default_region="global",
            client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        )

        endpoints = source.collect()

        self.assertEqual(len(endpoints), 2)
        self.assertEqual(endpoints[0].host, "1.1.1.1")
        self.assertEqual(endpoints[0].port, 8080)
        self.assertEqual(endpoints[0].region, "us")
        self.assertEqual(endpoints[1].scheme, "https")
        self.assertEqual(endpoints[1].host, "two.test")

