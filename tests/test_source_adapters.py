from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.domain.proxy import ProxyEndpoint  # noqa: E402
from proxy_pool.sources import CompositeProxySource, InlineProxySource  # noqa: E402


class StaticProxySource:
    def __init__(self, endpoints: list[ProxyEndpoint]) -> None:
        self._endpoints = endpoints

    def collect(self) -> list[ProxyEndpoint]:
        return list(self._endpoints)


class SourceAdaptersTest(unittest.TestCase):
    def test_inline_source_parses_and_deduplicates(self) -> None:
        source = InlineProxySource(
            "http://one.test:8080, one.test:8080\nhttps://two.test:8443",
            default_region="us",
        )

        endpoints = source.collect()

        self.assertEqual(len(endpoints), 2)
        self.assertEqual(endpoints[0].region, "us")
        self.assertEqual(endpoints[0].host, "one.test")
        self.assertEqual(endpoints[1].scheme, "https")

    def test_composite_source_merges_without_duplicates(self) -> None:
        first = StaticProxySource(
            [
                ProxyEndpoint(scheme="http", host="one.test", port=8080),
                ProxyEndpoint(scheme="http", host="dup.test", port=8081),
            ]
        )
        second = StaticProxySource(
            [
                ProxyEndpoint(scheme="http", host="dup.test", port=8081),
                ProxyEndpoint(scheme="https", host="two.test", port=8443),
            ]
        )

        endpoints = CompositeProxySource([first, second]).collect()

        self.assertEqual([endpoint.host for endpoint in endpoints], ["one.test", "dup.test", "two.test"])

