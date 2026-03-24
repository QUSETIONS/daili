from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Mapping

from .domain.proxy import ProxyEndpoint
from .sources import CompositeProxySource, FileProxySource, InlineProxySource, ProxySourceAdapter
from .infrastructure.http_api_source import HttpApiProxySource


SourceFactory = Callable[[Mapping[str, object]], ProxySourceAdapter]


@dataclass(frozen=True, slots=True)
class SourceSpec:
    kind: str
    config: Mapping[str, object]


class SourceRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, SourceFactory] = {}

    def register(self, kind: str, factory: SourceFactory) -> None:
        normalized = kind.strip().lower()
        if not normalized:
            raise ValueError("source kind cannot be empty")
        self._factories[normalized] = factory

    def create(self, spec: SourceSpec) -> ProxySourceAdapter:
        kind = spec.kind.strip().lower()
        factory = self._factories.get(kind)
        if factory is None:
            raise KeyError(f"unknown source kind: {spec.kind}")

        source = factory(spec.config)
        if not hasattr(source, "collect"):
            raise TypeError(f"factory for kind '{spec.kind}' must return a proxy source")
        return source

    def compose(self, specs: list[SourceSpec]) -> CompositeProxySource:
        return CompositeProxySource([self.create(spec) for spec in specs])

    def has(self, kind: str) -> bool:
        return kind.strip().lower() in self._factories


def build_default_source_registry() -> SourceRegistry:
    registry = SourceRegistry()
    registry.register("inline", _build_inline_source)
    registry.register("file", _build_file_source)
    registry.register("http_api", _build_http_api_source)
    return registry


def _build_inline_source(config: Mapping[str, object]) -> ProxySourceAdapter:
    raw_value = str(config.get("raw_value", ""))
    default_region = _optional_text(config.get("default_region"))
    return InlineProxySource(raw_value=raw_value, default_region=default_region)


def _build_file_source(config: Mapping[str, object]) -> ProxySourceAdapter:
    path = str(config.get("path", ""))
    if not path:
        raise ValueError("file source requires a path")
    default_region = _optional_text(config.get("default_region"))
    return FileProxySource(path=path, default_region=default_region)


def _build_http_api_source(config: Mapping[str, object]) -> ProxySourceAdapter:
    url = str(config.get("url", ""))
    if not url:
        raise ValueError("http_api source requires a url")

    headers = _optional_mapping(config.get("headers"))
    timeout_seconds = float(config.get("timeout_seconds", 10.0))
    client_factory = config.get("client_factory")

    return HttpApiProxySource(
        url=url,
        items_path=str(config.get("items_path", "data")),
        method=str(config.get("method", "GET")),
        default_scheme=str(config.get("default_scheme", "http")),
        default_region=_optional_text(config.get("default_region")),
        host_field=str(config.get("host_field", "host")),
        port_field=str(config.get("port_field", "port")),
        scheme_field=str(config.get("scheme_field", "scheme")),
        url_field=_optional_text(config.get("url_field")),
        username_field=str(config.get("username_field", "username")),
        password_field=str(config.get("password_field", "password")),
        region_field=str(config.get("region_field", "region")),
        headers=headers,
        timeout_seconds=timeout_seconds,
        client_factory=client_factory if callable(client_factory) else None,
    )


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_mapping(value: object) -> Mapping[str, str] | None:
    if value is None:
        return None
    if isinstance(value, Mapping):
        return {str(key): str(item) for key, item in value.items()}
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("headers must decode to an object")
        return {str(key): str(item) for key, item in parsed.items()}
    raise TypeError("headers must be a mapping or JSON object string")
