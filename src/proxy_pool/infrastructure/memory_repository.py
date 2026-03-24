from __future__ import annotations

import threading
from collections import defaultdict

from ..domain.proxy import ProxyRecord, ProxyStatus


class MemoryProxyRepository:
    def __init__(self) -> None:
        self._records: dict[str, ProxyRecord] = {}
        self._lock = threading.Lock()

    def upsert(self, record: ProxyRecord) -> None:
        with self._lock:
            self._records[record.identity] = record

    def get(self, key: str) -> ProxyRecord | None:
        with self._lock:
            return self._records.get(key)

    def list_all(self) -> list[ProxyRecord]:
        with self._lock:
            return list(self._records.values())

    def list_by_status(self, status: ProxyStatus) -> list[ProxyRecord]:
        with self._lock:
            return [record for record in self._records.values() if record.status == status]

    def grouped_by_region(self) -> dict[str, list[ProxyRecord]]:
        with self._lock:
            grouped: dict[str, list[ProxyRecord]] = defaultdict(list)
            for record in self._records.values():
                region = record.endpoint.region or "global"
                grouped[region].append(record)
            return dict(grouped)
