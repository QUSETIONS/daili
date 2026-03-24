from __future__ import annotations

import fnmatch
import json
import sys
from collections import defaultdict
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proxy_pool.domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus  # noqa: E402
from proxy_pool.infrastructure.redis_repository import RedisProxyRepository  # noqa: E402


class FakeRedisClient:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.sets: dict[str, set[str]] = defaultdict(set)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def sadd(self, key: str, value: str) -> None:
        self.sets[key].add(value)

    def srem(self, key: str, value: str) -> None:
        self.sets[key].discard(value)

    def smembers(self, key: str) -> set[str]:
        return set(self.sets.get(key, set()))

    def keys(self, pattern: str) -> list[str]:
        return [key for key in self.values if fnmatch.fnmatch(key, pattern)]

    def scan_iter(self, pattern: str) -> list[str]:
        return self.keys(pattern)


class RedisRepositoryTest(unittest.TestCase):
    def test_upsert_persists_and_lists_records_by_status(self) -> None:
        client = FakeRedisClient()
        repo = RedisProxyRepository(redis_url="redis://unused", client=client)
        record = ProxyRecord(
            endpoint=ProxyEndpoint(scheme="http", host="one.test", port=8080, region="us"),
            status=ProxyStatus.AVAILABLE,
            score=0.85,
        )

        repo.upsert(record)

        loaded = repo.get(record.identity)
        available = repo.list_by_status(ProxyStatus.AVAILABLE)
        all_records = repo.list_all()

        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.endpoint.host, "one.test")
        self.assertEqual(len(available), 1)
        self.assertEqual(available[0].identity, record.identity)
        self.assertEqual(len(all_records), 1)

