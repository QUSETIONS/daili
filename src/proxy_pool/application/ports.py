from __future__ import annotations

from datetime import datetime
from typing import Protocol, Iterable

from ..domain.proxy import ProxyEndpoint, ProxyRecord, VerificationResult, ProxyStatus


class Clock(Protocol):
    def now(self) -> datetime: ...


class ProxyRepository(Protocol):
    def upsert(self, record: ProxyRecord) -> None: ...
    def get(self, key: str) -> ProxyRecord | None: ...
    def list_all(self) -> list[ProxyRecord]: ...
    def list_by_status(self, status: ProxyStatus) -> list[ProxyRecord]: ...


class ProxyVerifier(Protocol):
    def verify(self, endpoint: ProxyEndpoint) -> VerificationResult: ...


class ProxySource(Protocol):
    def collect(self) -> Iterable[ProxyEndpoint]: ...

