from __future__ import annotations

import json
from dataclasses import dataclass
from os import environ
from typing import Mapping


@dataclass(frozen=True, slots=True)
class Settings:
    app_name: str = "proxy-pool"
    storage_backend: str = "memory"
    redis_url: str = "redis://localhost:6379/0"
    default_region: str = "global"
    check_limit: int = 5000
    max_failures: int = 3
    min_score: float = 0.0
    source_file: str | None = None
    source_inline: str | None = None
    source_http_api_url: str | None = None
    source_http_api_items_path: str = "data"
    source_http_api_method: str = "GET"
    source_http_api_headers_json: str | None = None
    source_http_api_default_scheme: str = "http"
    source_http_api_default_region: str | None = None
    source_http_api_host_field: str = "host"
    source_http_api_port_field: str = "port"
    source_http_api_scheme_field: str = "scheme"
    source_http_api_url_field: str | None = None
    source_http_api_username_field: str = "username"
    source_http_api_password_field: str = "password"
    source_http_api_region_field: str = "region"
    source_http_api_timeout_seconds: float = 10.0
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    worker_interval_seconds: float = 60.0
    verifier_url: str = "https://api.ipify.org?format=json"
    verifier_timeout_seconds: float = 5.0


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    source = env if env is not None else environ
    return Settings(
        app_name=source.get("PROXY_POOL_APP_NAME", "proxy-pool"),
        storage_backend=source.get("PROXY_POOL_STORAGE_BACKEND", "memory"),
        redis_url=source.get("PROXY_POOL_REDIS_URL", "redis://localhost:6379/0"),
        default_region=source.get("PROXY_POOL_DEFAULT_REGION", "global"),
        check_limit=int(source.get("PROXY_POOL_CHECK_LIMIT", "100")),
        max_failures=int(source.get("PROXY_POOL_MAX_FAILURES", "3")),
        min_score=float(source.get("PROXY_POOL_MIN_SCORE", "0.0")),
        source_file=source.get("PROXY_POOL_SOURCE_FILE") or None,
        source_inline=source.get("PROXY_POOL_SOURCE_INLINE") or None,
        source_http_api_url=source.get("PROXY_POOL_SOURCE_HTTP_API_URL") or None,
        source_http_api_items_path=source.get("PROXY_POOL_SOURCE_HTTP_API_ITEMS_PATH", "data"),
        source_http_api_method=source.get("PROXY_POOL_SOURCE_HTTP_API_METHOD", "GET"),
        source_http_api_headers_json=source.get("PROXY_POOL_SOURCE_HTTP_API_HEADERS_JSON") or None,
        source_http_api_default_scheme=source.get("PROXY_POOL_SOURCE_HTTP_API_DEFAULT_SCHEME", "http"),
        source_http_api_default_region=source.get("PROXY_POOL_SOURCE_HTTP_API_DEFAULT_REGION") or None,
        source_http_api_host_field=source.get("PROXY_POOL_SOURCE_HTTP_API_HOST_FIELD", "host"),
        source_http_api_port_field=source.get("PROXY_POOL_SOURCE_HTTP_API_PORT_FIELD", "port"),
        source_http_api_scheme_field=source.get("PROXY_POOL_SOURCE_HTTP_API_SCHEME_FIELD", "scheme"),
        source_http_api_url_field=source.get("PROXY_POOL_SOURCE_HTTP_API_URL_FIELD") or None,
        source_http_api_username_field=source.get("PROXY_POOL_SOURCE_HTTP_API_USERNAME_FIELD", "username"),
        source_http_api_password_field=source.get("PROXY_POOL_SOURCE_HTTP_API_PASSWORD_FIELD", "password"),
        source_http_api_region_field=source.get("PROXY_POOL_SOURCE_HTTP_API_REGION_FIELD", "region"),
        source_http_api_timeout_seconds=float(source.get("PROXY_POOL_SOURCE_HTTP_API_TIMEOUT_SECONDS", "10.0")),
        api_host=source.get("PROXY_POOL_API_HOST", "0.0.0.0"),
        api_port=int(source.get("PROXY_POOL_API_PORT", "8000")),
        worker_interval_seconds=float(source.get("PROXY_POOL_WORKER_INTERVAL_SECONDS", "60.0")),
        verifier_url=source.get("PROXY_POOL_VERIFIER_URL", "https://api.ipify.org?format=json"),
        verifier_timeout_seconds=float(source.get("PROXY_POOL_VERIFIER_TIMEOUT_SECONDS", "5.0")),
    )


def load_http_api_headers(settings: Settings) -> dict[str, str] | None:
    if settings.source_http_api_headers_json is None:
        return None

    payload = settings.source_http_api_headers_json.strip()
    if not payload:
        return None

    parsed = json.loads(payload)
    if not isinstance(parsed, dict):
        raise ValueError("PROXY_POOL_SOURCE_HTTP_API_HEADERS_JSON must decode to an object")

    return {str(key): str(value) for key, value in parsed.items()}
