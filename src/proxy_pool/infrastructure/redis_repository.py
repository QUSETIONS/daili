from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

from ..domain.proxy import ProxyEndpoint, ProxyRecord, ProxyStatus

try:
    import redis
except ImportError:  # pragma: no cover - optional dependency
    redis = None


class RedisProxyRepository:
    def __init__(
        self,
        redis_url: str,
        namespace: str = "proxy_pool",
        client: Any | None = None,
    ) -> None:
        if client is None:
            if redis is None:
                raise RuntimeError("Install the 'redis' extra to use RedisProxyRepository")
            client = redis.Redis.from_url(redis_url, decode_responses=True)

        self._client = client
        self._namespace = namespace

    def upsert(self, record: ProxyRecord) -> None:
        self._client.set(self._record_key(record.identity), json.dumps(_record_to_dict(record)))

        for status in ProxyStatus:
            self._client.srem(self._status_key(status), record.identity)
        self._client.sadd(self._status_key(record.status), record.identity)

    def get(self, key: str) -> ProxyRecord | None:
        payload = self._client.get(self._record_key(key))
        if payload is None:
            return None
        return _record_from_dict(json.loads(payload))

    def list_all(self) -> list[ProxyRecord]:
        records: list[ProxyRecord] = []
        for key in self._client.scan_iter(self._record_key("*")):
            payload = self._client.get(key)
            if payload is None:
                continue
            records.append(_record_from_dict(json.loads(payload)))
        return records

    def list_by_status(self, status: ProxyStatus) -> list[ProxyRecord]:
        identities = self._client.smembers(self._status_key(status))
        records: list[ProxyRecord] = []
        for identity in identities:
            record = self.get(identity)
            if record is not None:
                records.append(record)
        return records

    def _record_key(self, identity: str) -> str:
        return f"{self._namespace}:record:{identity}"

    def _status_key(self, status: ProxyStatus) -> str:
        return f"{self._namespace}:status:{status.value}"


def _record_to_dict(record: ProxyRecord) -> dict[str, Any]:
    return {
        "endpoint": asdict(record.endpoint),
        "status": record.status.value,
        "score": record.score,
        "failure_count": record.failure_count,
        "last_checked_at": record.last_checked_at.isoformat() if record.last_checked_at is not None else None,
        "last_error": record.last_error,
    }


def _record_from_dict(payload: dict[str, Any]) -> ProxyRecord:
    endpoint_data = payload["endpoint"]
    endpoint = ProxyEndpoint(**endpoint_data)
    checked_at_raw = payload.get("last_checked_at")
    return ProxyRecord(
        endpoint=endpoint,
        status=ProxyStatus(payload["status"]),
        score=float(payload.get("score", 0.0)),
        failure_count=int(payload.get("failure_count", 0)),
        last_checked_at=datetime.fromisoformat(checked_at_raw) if checked_at_raw else None,
        last_error=payload.get("last_error"),
    )
