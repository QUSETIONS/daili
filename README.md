# Proxy Pool Python Skeleton

This repository is a clean, layered starting point for a proxy pool service.

## Layout

```text
src/proxy_pool/
  domain/         # Proxy entity, status, and verification result
  application/     # Use cases and repository/verifier ports
  infrastructure/  # In-memory and Redis-backed adapters
  web/             # Optional FastAPI entry point
```

## Goals

- Keep proxy state and lifecycle rules in the domain layer.
- Make storage and verification replaceable through ports.
- Keep the API layer thin.

## Local Checks

```bash
python -m unittest discover -s tests
```

## Run

```bash
proxy-pool api
proxy-pool worker
```

## Source Adapters

- `PROXY_POOL_SOURCE_FILE`: newline or comma separated proxy list on disk
- `PROXY_POOL_SOURCE_INLINE`: inline proxy list from environment
- Sources are merged and deduplicated before entering the pool

## Source Registry

- Built-in kinds: `file` and `inline`
- Built-in HTTP API kind: `http_api`
- Custom kinds can be registered in `proxy_pool.source_registry.SourceRegistry`
- `build_source(settings, registry=...)` and `build_worker(settings, registry=...)` accept injected registries

Example:

```python
from proxy_pool.source_registry import SourceRegistry, SourceSpec

registry = SourceRegistry()
registry.register("vendor", lambda config: VendorProxySource(api_key=config["api_key"]))
source = registry.create(SourceSpec(kind="vendor", config={"api_key": "secret"}))
```

### HTTP API Example

```bash
PROXY_POOL_SOURCE_HTTP_API_URL=https://vendor.example/proxies
PROXY_POOL_SOURCE_HTTP_API_ITEMS_PATH=data
PROXY_POOL_SOURCE_HTTP_API_HOST_FIELD=ip
PROXY_POOL_SOURCE_HTTP_API_PORT_FIELD=port
PROXY_POOL_SOURCE_HTTP_API_HEADERS_JSON='{"Authorization":"Bearer TOKEN"}'
```

## Monitoring

- `GET /dashboard`: HTML dashboard with pool health and record table
- `GET /metrics`: Prometheus-style metrics export
- Template stack: `deploy/monitoring/docker-compose.yml`

## Docker

```bash
docker compose up --build
```

## Optional Extras

```bash
pip install -e .[api,redis]
```
