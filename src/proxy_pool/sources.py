from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .domain.proxy import ProxyEndpoint


class ProxySourceAdapter(Protocol):
    def collect(self) -> list[ProxyEndpoint]: ...


@dataclass(slots=True)
class InlineProxySource:
    raw_value: str
    default_region: str | None = None

    def collect(self) -> list[ProxyEndpoint]:
        endpoints: list[ProxyEndpoint] = []
        seen: set[str] = set()

        for token in _split_inline_values(self.raw_value):
            url = token if "://" in token else f"http://{token}"
            endpoint = ProxyEndpoint.from_url(url, region=self.default_region)
            if endpoint.key in seen:
                continue
            seen.add(endpoint.key)
            endpoints.append(endpoint)

        return endpoints


@dataclass(slots=True)
class CompositeProxySource:
    sources: list[ProxySourceAdapter]

    def collect(self) -> list[ProxyEndpoint]:
        endpoints: list[ProxyEndpoint] = []
        seen: set[str] = set()

        for source in self.sources:
            for endpoint in source.collect():
                if endpoint.key in seen:
                    continue
                seen.add(endpoint.key)
                endpoints.append(endpoint)

        return endpoints


@dataclass(slots=True)
class FileProxySource:
    path: str | Path
    default_region: str | None = None

    def collect(self) -> list[ProxyEndpoint]:
        file_path = Path(self.path)
        if not file_path.exists():
            return []

        return InlineProxySource(
            file_path.read_text(encoding="utf-8"),
            default_region=self.default_region,
        ).collect()


def _split_inline_values(raw_value: str) -> list[str]:
    values: list[str] = []
    for chunk in raw_value.replace("\n", ",").split(","):
        value = chunk.strip()
        if not value or value.startswith("#"):
            continue
        values.append(value)
    return values

