from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.config import Settings  # noqa: E402
from proxy_pool.domain.proxy import ProxyEndpoint  # noqa: E402
from proxy_pool.runtime import build_source  # noqa: E402
from proxy_pool.source_registry import SourceRegistry  # noqa: E402


class RuntimeSourceRegistryTest(unittest.TestCase):
    def test_build_source_uses_injected_registry(self) -> None:
        registry = SourceRegistry()
        registry.register(
            "inline",
            lambda config: _SingleProxySource(ProxyEndpoint(scheme="http", host="custom.test", port=9090)),
        )

        source = build_source(
            Settings(source_inline="host=ignored"),
            registry=registry,
        )

        endpoints = source.collect()

        self.assertEqual(len(endpoints), 1)
        self.assertEqual(endpoints[0].host, "custom.test")


class _SingleProxySource:
    def __init__(self, endpoint: ProxyEndpoint) -> None:
        self._endpoint = endpoint

    def collect(self) -> list[ProxyEndpoint]:
        return [self._endpoint]
