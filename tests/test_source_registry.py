from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.domain.proxy import ProxyEndpoint  # noqa: E402
from proxy_pool.source_registry import SourceRegistry, SourceSpec  # noqa: E402


class StaticAdapter:
    def __init__(self, endpoints: list[ProxyEndpoint]) -> None:
        self._endpoints = endpoints

    def collect(self) -> list[ProxyEndpoint]:
        return list(self._endpoints)


class SourceRegistryTest(unittest.TestCase):
    def test_registry_builds_registered_source_kind(self) -> None:
        registry = SourceRegistry()
        registry.register(
            "static",
            lambda config: StaticAdapter(
                [
                    ProxyEndpoint(scheme="http", host=str(config["host"]), port=int(config["port"])),
                    ProxyEndpoint(scheme="https", host="extra.test", port=9443),
                ]
            ),
        )

        source = registry.create(SourceSpec(kind="static", config={"host": "one.test", "port": 8080}))

        endpoints = source.collect()

        self.assertEqual([endpoint.host for endpoint in endpoints], ["one.test", "extra.test"])

    def test_registry_rejects_unknown_source_kind(self) -> None:
        registry = SourceRegistry()

        with self.assertRaises(KeyError):
            registry.create(SourceSpec(kind="missing", config={}))

    def test_default_registry_exposes_http_api_kind(self) -> None:
        from proxy_pool.source_registry import build_default_source_registry

        registry = build_default_source_registry()

        self.assertTrue(registry.has("http_api"))
