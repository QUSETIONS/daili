from __future__ import annotations

from dataclasses import dataclass

from .application.service import ProxyPoolService
from .config import Settings, load_http_api_headers
from .domain.proxy import ProxyEndpoint, VerificationResult
from .infrastructure.httpx_verifier import HttpxProxyVerifier
from .infrastructure.memory_repository import MemoryProxyRepository
from .infrastructure.redis_repository import RedisProxyRepository
from .source_registry import SourceRegistry, SourceSpec, build_default_source_registry
from .worker import ProxyPoolScheduler, ProxyPoolWorker


@dataclass(slots=True)
class NullProxySource:
    def collect(self) -> list[ProxyEndpoint]:
        return []


def build_repository(settings: Settings):
    if settings.storage_backend.lower() == "redis":
        return RedisProxyRepository(redis_url=settings.redis_url)
    return MemoryProxyRepository()


def build_verifier(settings: Settings):
    return HttpxProxyVerifier(probe_url=settings.verifier_url, timeout_seconds=settings.verifier_timeout_seconds)


def build_service(settings: Settings) -> ProxyPoolService:
    return ProxyPoolService(
        repository=build_repository(settings),
        verifier=build_verifier(settings),
        settings=settings,
    )


def build_source(settings: Settings, registry: SourceRegistry | None = None):
    specs = []
    if settings.source_file:
        specs.append(SourceSpec(kind="file", config={"path": settings.source_file, "default_region": settings.default_region}))
    if settings.source_inline:
        specs.append(SourceSpec(kind="inline", config={"raw_value": settings.source_inline, "default_region": settings.default_region}))
    if settings.source_http_api_url:
        specs.append(
            SourceSpec(
                kind="http_api",
                config={
                    "url": settings.source_http_api_url,
                    "items_path": settings.source_http_api_items_path,
                    "method": settings.source_http_api_method,
                    "headers": load_http_api_headers(settings),
                    "default_scheme": settings.source_http_api_default_scheme,
                    "default_region": settings.source_http_api_default_region or settings.default_region,
                    "host_field": settings.source_http_api_host_field,
                    "port_field": settings.source_http_api_port_field,
                    "scheme_field": settings.source_http_api_scheme_field,
                    "url_field": settings.source_http_api_url_field,
                    "username_field": settings.source_http_api_username_field,
                    "password_field": settings.source_http_api_password_field,
                    "region_field": settings.source_http_api_region_field,
                    "timeout_seconds": settings.source_http_api_timeout_seconds,
                },
            )
        )

    if not specs:
        return NullProxySource()

    registry = registry or build_default_source_registry()
    if len(specs) == 1:
        return registry.create(specs[0])
    return registry.compose(specs)


def build_worker(
    settings: Settings,
    service: ProxyPoolService | None = None,
    registry: SourceRegistry | None = None,
) -> ProxyPoolWorker:
    return ProxyPoolWorker(service=service or build_service(settings), source=build_source(settings, registry=registry))


def build_scheduler(
    settings: Settings,
    worker: ProxyPoolWorker | None = None,
    registry: SourceRegistry | None = None,
) -> ProxyPoolScheduler:
    return ProxyPoolScheduler(
        worker=worker or build_worker(settings, registry=registry),
        interval_seconds=settings.worker_interval_seconds,
    )
