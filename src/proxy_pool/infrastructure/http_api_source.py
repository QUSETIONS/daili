from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Callable, Any

from ..domain.proxy import ProxyEndpoint

try:
    import httpx
except ImportError:  # pragma: no cover - optional dependency
    httpx = None


ClientFactory = Callable[[], Any]


@dataclass(slots=True)
class HttpApiProxySource:
    url: str
    items_path: str = "data"
    method: str = "GET"
    default_scheme: str = "http"
    default_region: str | None = None
    host_field: str = "host"
    port_field: str = "port"
    scheme_field: str = "scheme"
    url_field: str | None = None
    username_field: str = "username"
    password_field: str = "password"
    region_field: str = "region"
    headers: Mapping[str, str] | None = None
    timeout_seconds: float = 10.0
    client_factory: ClientFactory | None = None

    def collect(self) -> list[ProxyEndpoint]:
        client = self._build_client()
        close_client = hasattr(client, "__enter__") and hasattr(client, "__exit__")

        try:
            if close_client:
                with client as session:
                    return self._collect_with_session(session)
            return self._collect_with_session(client)
        finally:
            if not close_client and hasattr(client, "close"):
                client.close()

    def _build_client(self) -> Any:
        if self.client_factory is not None:
            return self.client_factory()

        if httpx is None:
            raise RuntimeError("Install the 'api' extra to use HttpApiProxySource")

        return httpx.Client(timeout=self.timeout_seconds, follow_redirects=True, trust_env=False)

    def _collect_with_session(self, client: Any) -> list[ProxyEndpoint]:
        response = client.request(
            self.method.upper(),
            self.url,
            headers=dict(self.headers or {}),
        )
        response.raise_for_status()

        payload = response.json()
        items = _extract_items(payload, self.items_path)
        endpoints: list[ProxyEndpoint] = []
        seen: set[str] = set()

        for item in items:
            endpoint = _parse_endpoint(
                item,
                default_scheme=self.default_scheme,
                default_region=self.default_region,
                host_field=self.host_field,
                port_field=self.port_field,
                scheme_field=self.scheme_field,
                url_field=self.url_field,
                username_field=self.username_field,
                password_field=self.password_field,
                region_field=self.region_field,
            )
            if endpoint.key in seen:
                continue
            seen.add(endpoint.key)
            endpoints.append(endpoint)

        return endpoints


def _extract_items(payload: object, items_path: str) -> list[Mapping[str, object]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, Mapping)]

    if not isinstance(payload, Mapping):
        raise TypeError("HTTP API response must be a list or mapping")

    current: object = payload
    for part in items_path.split("."):
        if not part:
            continue
        if not isinstance(current, Mapping) or part not in current:
            raise KeyError(f"missing response path segment: {part}")
        current = current[part]

    if not isinstance(current, list):
        raise TypeError("items_path must resolve to a list of proxy items")

    return [item for item in current if isinstance(item, Mapping)]


def _parse_endpoint(
    item: Mapping[str, object],
    *,
    default_scheme: str,
    default_region: str | None,
    host_field: str,
    port_field: str,
    scheme_field: str,
    url_field: str | None,
    username_field: str,
    password_field: str,
    region_field: str,
) -> ProxyEndpoint:
    if url_field and item.get(url_field):
        return ProxyEndpoint.from_url(_as_text(item[url_field]), region=_optional_text(item.get(region_field)) or default_region)

    host = _as_text(item.get(host_field))
    port_raw = item.get(port_field)
    if not host or port_raw is None:
        raise ValueError("proxy item must include host and port or a full URL")

    return ProxyEndpoint(
        scheme=_optional_text(item.get(scheme_field)) or default_scheme,
        host=host,
        port=int(port_raw),
        username=_optional_text(item.get(username_field)),
        password=_optional_text(item.get(password_field)),
        region=_optional_text(item.get(region_field)) or default_region,
    )


def _as_text(value: object) -> str:
    text = _optional_text(value)
    if text is None:
        raise ValueError("expected non-empty text")
    return text


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None

